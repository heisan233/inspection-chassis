"""宿主机对单次导航预检的容器操作。所有启动参数由宿主机决定。"""

import fcntl
import os
from pathlib import Path
import re
import subprocess
import time

NAV = Path(__file__).resolve().parents[1]
TOOLS = NAV / "scripts" / "functions"
OFFLINE = NAV / "docker" / "arm64"
PROBE = Path(__file__).with_name("plan_runtime.py")


def inspection_mode_root():
    return Path(os.environ.get("INSPECTION_MODE_ROOT", NAV.parents[1] / "deploy/mode"))


def bind(source, target, readonly=True):
    if "," in str(source):
        raise ValueError("挂载目录不能包含逗号")
    spec = f"type=bind,source={source},target={target}"
    return ["--mount", spec + (",readonly" if readonly else "")]


def command(args, log, *, timeout=35, env=None):
    with log.open("a") as stream:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stream,
            text=True, env=env, timeout=timeout,
        )
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} 退出码 {result.returncode}，请查看 {log}")
    return result.stdout.strip()


class DockerSession:
    def __init__(self, task, run, output, image, recording):
        self.run = run
        self.output = output
        self.image = image
        self.recording = recording
        self.log = output / "host.log"
        self.cidfile = output / "instance.cid"
        self.task = task
        self.container = None
        self.nav_output = None
        self.console = None
        self.probe = None
        self.route_lock = None
        self.mode_fd = None

    def _lock_inspection_mode(self):
        # bridge 可在调试期间待命，实车会话与 guard.py 共用模式锁直至容器回收。
        mode = inspection_mode_root()
        self.mode_fd = os.open(mode, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(self.mode_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("正在切换工作模式") from exc
        if (mode / "debug").exists():
            raise RuntimeError("调试模式禁止启动巡检导航")

    def open(self):
        if self.recording:
            self.replay()
        else:
            self._lock_inspection_mode()
            # 复用原脚本的 DDS、实车互斥和资源限制，拒绝接管已运行的容器。
            path = Path(f"/tmp/inspection-navigation-route-{os.getuid()}.lock")
            fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            self.route_lock = os.fdopen(fd, "a")
            if os.fstat(fd).st_uid != os.getuid():
                raise RuntimeError("导航锁所属用户异常")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("已有键盘或导航任务，拒绝接管") from exc
            env = dict(os.environ, NAV_IMAGE=self.image, NAV_PLAN_CIDFILE=str(self.cidfile),
                       NAV_PLAN_TASK=self.task)
            command(["bash", str(TOOLS / "start_navigation.sh"), str(self.run), "--no-wait"],
                    self.log, env=env, timeout=70)
        self.container = self.read_id()
        if not self.container:
            raise RuntimeError("未取得本任务的容器 ID")
        if not self.recording:
            self.nav_output = command([
                "docker", "inspect", "--format", '{{index .Config.Labels "inspection.navigation.output-dir"}}',
                self.container,
            ], self.log)
            if (Path(self.nav_output).parent != self.run / "navigation"
                    or not Path(self.nav_output).name.startswith("nav-")
                    or Path(self.nav_output).resolve() != Path(self.nav_output)):
                self.nav_output = None
                raise RuntimeError("本轮导航日志目录与地图不符")
            self.console = (self.output / "runtime.log").open("w")
            self.probe = subprocess.Popen(
                ["docker", "exec", "-e", "PYTHONPATH=/plan-tools",
                 "-e", "PYTHONDONTWRITEBYTECODE=1", self.container,
                 "/usr/local/bin/inspection-navigation-entrypoint", "python3", "-u", "/probe.py"],
                stdin=subprocess.DEVNULL, stdout=self.console, stderr=subprocess.STDOUT,
            )

    def replay(self):
        # manager 看不到录包路径，也不能设置 Docker 参数、网络或启动命令。
        command([
            "docker", "run", "--detach", "--init", "--rm", "--pull", "never",
            "--platform", "linux/arm64", "--runtime", "runc", "--network", "none",
            "--ipc", "private", "--cidfile", str(self.cidfile),
            "--name", f"inspection-replay-{self.task}", "--label", f"inspection.plan={self.task}",
            "--stop-signal", "SIGINT", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
            "-e", "ROS_DOMAIN_ID=79", "-e", "ROS_LOCALHOST_ONLY=1",
            "-e", "RMW_IMPLEMENTATION=rmw_fastrtps_cpp",
            "-e", "OMP_NUM_THREADS=2", "-e", "OPENBLAS_NUM_THREADS=1",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/plan-tools:/offline",
            *bind(self.recording, "/recording"), *bind(self.run / "mapping/maps", "/maps"),
            *bind(self.output / 'data', "/results", False), *bind(TOOLS, "/plan-tools"),
            *bind(OFFLINE, "/offline"), *bind(PROBE, "/probe.py"),
            self.image, "bash", "-ec",
            'exec python3 -u /probe.py --replay > /results/runtime.log 2>&1',
        ], self.log)

    def read_id(self):
        if not self.cidfile.exists():
            return None
        cid = self.cidfile.read_text().strip()
        if not re.fullmatch("[0-9a-f]{64}", cid):
            raise RuntimeError("容器 ID 格式无效，拒绝清理")
        return cid

    def container_alive(self):
        ids = command(["docker", "ps", "--no-trunc", "--filter", f"id={self.container}",
                       "--format", "{{.ID}}"], self.log, timeout=6)
        if ids != self.container:
            raise RuntimeError("本任务的导航容器提前退出")

    def running(self):
        self.container_alive()
        if self.probe and self.probe.poll() is not None:
            raise RuntimeError(f"纯规划进程提前退出，请查看 {self.output}/runtime.log")

    def close(self):
        try:
            self._release_container()
        finally:
            if self.route_lock:
                self.route_lock.close()
                self.route_lock = None
            if self.mode_fd is not None:
                os.close(self.mode_fd)
                self.mode_fd = None

    def _release_container(self):
        # ID 文件仅由 docker run 在创建实例后写入。绝不按名称关闭其他任务。
        self.container = self.container or self.read_id()
        if self.container:
            show = ["docker", "ps", "-a", "--no-trunc", "--filter", f"id={self.container}",
                    "--format", "{{.ID}}"]
            if command(show, self.log) == self.container:
                owned = command([*show, "--filter", f"label=inspection.plan={self.task}"], self.log)
                if owned != self.container:
                    raise RuntimeError("容器与任务标签不匹配，拒绝停止")
                try:
                    command(["docker", "stop", "-t", "10", self.container], self.log, timeout=20)
                except (RuntimeError, subprocess.TimeoutExpired):
                    if command(show, self.log):
                        raise
            for _ in range(25):
                if not command(show, self.log):
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("本轮导航容器仍未释放")
        if (self.nav_output and Path(self.nav_output).resolve() == Path(self.nav_output)
                and (Path(self.nav_output) / ".rviz.pid").is_file()):
            # 只清理该任务输出目录所记录的 RViz，不能影响其他桌面程序。
            command(["bash", "-c", 'source "$1"; stop_rviz_for_output "$2"',
                     "rviz", str(TOOLS / "common.sh"), str(self.nav_output)], self.log)
        if self.console:
            try:
                if self.probe:
                    self.probe.wait(timeout=5)
            finally:
                self.console.close()
