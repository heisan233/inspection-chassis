<a id="contributing-guidelines"></a>
# 贡献准则
感谢您对促进 `ethercat_driver_ros2`无论是错误报告,新特性,修正,还是其他文件,我们都非常珍视社区的反馈和贡献.

 请通过本文件阅读,然后提交任何问题或提出请求,以确保我们掌握一切必要信息,对您的错误报告或意见作出有效反应。


<a id="reporting-bugsfeature-requests"></a>
## 报告 Bugs/Feature 请求
 我们欢迎您使用 GitHub 问题跟踪器来报告错误或建议特性。

申请时,请检查 [existing open][issues],或 [recently closed][closed-issues]问题是为了确保别人还没有报告这个问题。

 请尽可能多地包含信息。 这样的细节非常有用 :

*  可复制的测试案例或一系列步骤
*  我们的代码版本正在使用
*  你对错误所做的任何修改
* 环境或部署方面的任何异常

<a id="installation-of-pre-commit-checks-and-hooks"></a>
## 安装承诺前检查和钩子
 为加快开发速度,确保代码格式正确,我们使用预先承诺的检查和钩子。安装这些检查和钩子,请遵循以下指示:
  1. 安装用于检查代码的软件包 :
```bash
$ sudo apt-get -y install clang-format-10 python3-autopep8 ament-cmake-uncrustify python3-ament-cpplint python3-ament-lint-cmake python3-ament-copyright
$ pip install doc8
```
  2. 安装预承诺 : `pip install pre-commit`
  3. 配置钩子, 使其运行在每次任务上 : `pre-commit install`

 您可以在寄存器上手动运行预承诺,以检查代码格式是否正确.
 要做到这一点,运行 `pre-commit run --all-files`  在寄存器的根部。

<a id="contributing-via-pull-requests"></a>
##  通过拉请求提供
 通过拉动请求提供的材料非常感谢。在向我们发出拉动请求之前,请确保:

1.  您正在对“主 ” 分支上的最新消息源进行搜索。
2.  你检查现有的开放, 最近合并, 拉请求 以确保别人还没有解决 这个问题。
3.  您使用预承诺检查来纠正格式化问题。
4.  你打开一个问题来讨论任何重要的工作 - 我们不希望你浪费时间。

**NOTE :** 协助编写文件,协助编写《公约》第22条所载狮身人面像的网页。 ethercat_driver_ros2/sphinx文件夹。

 请给我们一个拉拉请求:

1. 叉宝藏.
2. 修改源; 请关注您正在贡献的具体变化。
   如果你也重新调整所有代码, 我们很难专注于你的改变。
1.  确保通过当地考试。
2. 以明确的承诺信息向您的叉子承诺。
3. 发送拉动请求,回答拉动请求界面中的任何默认问题.
4. 注意任何自动操作 CI  在拉力请求中报告失败,并保持参与对话.

GitHub 提供了更多关于 [forking a repository](https://help.github.com/articles/fork-a-repo/) 和 [creating a pull request](https://help.github.com/articles/creating-a-pull-request/).


## Licensing
 您为此存储库所做的任何贡献都将依据Apache 2 许可证,根据该许可 [license](http://www.apache.org/licenses/LICENSE-2.0.html):

~~~
5. Submission of Contributions. Unless You explicitly state otherwise,
   any Contribution intentionally submitted for inclusion in the Work
   by You to the Licensor shall be under the terms and conditions of
   this License, without any additional terms or conditions.
   Notwithstanding the above, nothing herein shall supersede or modify
   the terms of any separate license agreement you may have executed
   with Licensor regarding such Contributions.
~~~
