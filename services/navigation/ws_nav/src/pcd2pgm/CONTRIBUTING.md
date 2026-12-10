<a id="contributing-guidelines"></a>
# 贡献准则

感谢您对促进 `pcd2pgm`.
无论是错误报告、新特性、更正还是附加
 我们非常珍视我们社区的反馈和贡献。

 请通过本文件阅读,然后提交任何问题或提出请求,以确保我们拥有所有必要的资源。
信息以有效响应您的错误报告或贡献。

<a id="reporting-bugsfeature-requests"></a>
## 报告 Bugs/Feature 请求

 我们欢迎您使用 GitHub 问题跟踪器来报告错误或建议特性。

申请时,请检查 [existing open][issues],或 [recently closed][closed-issues],问题以确保
 别人还没有报告过这个问题
 请尽可能多地包含信息。 这样的细节非常有用 :

*  可复制的测试案例或一系列步骤
*  我们的代码版本正在使用
*  你对错误所做的任何修改
* 环境或部署方面的任何异常

<a id="contributing-via-pull-requests"></a>
##  通过拉请求提供

 请给我们一个拉拉请求:

1. 叉宝藏.
2. 修改源; 请关注您正在贡献的具体变化。
   如果你也重新调整所有代码, 我们很难专注于你的改变。
3.  确保通过当地考试。 (`colcon test` 和 `pre-commit run` (要求您安装预承诺 ) `pip3 install pre-commit`)
4. 以明确的承诺信息向您的叉子承诺。
5. 发送拉动请求,回答拉动请求界面中的任何默认问题.
6. 注意任何自动操作 CI  在拉力请求中报告失败,并保持参与对话.

GitHub 提供了更多关于 [forking a repository](https://help.github.com/articles/fork-a-repo/) 和
[creating a pull request](https://help.github.com/articles/creating-a-pull-request/).

<a id="finding-contributions-to-work-on"></a>
## 寻找对工作的贡献

审视现有问题是找到有助于解决问题的好办法。
 由于此项目默认使用默认的 GitHub 发行标签
  (enhancement/bug/duplicate/help wanted/invalid/question/wontfix),查看任何一个 ['help wanted'][help-wanted] issues
  是一个伟大的起点。

## Licensing

 你对这个寄存器的任何贡献
依据Apache 2 许可证,根据该许可证
[license](http://www.apache.org/licenses/LICENSE-2.0.html):

~~~
5. Submission of Contributions. Unless You explicitly state otherwise,
   any Contribution intentionally submitted for inclusion in the Work
   by You to the Licensor shall be under the terms and conditions of
   this License, without any additional terms or conditions.
   Notwithstanding the above, nothing herein shall supersede or modify
   the terms of any separate license agreement you may have executed
   with Licensor regarding such Contributions.
~~~

[issues]:https://github.com/LihanChen2004/pcd2pgm/issues
[非公开会议]:https://github.com/LihanChen2004/pcd2pgm/issues?utf8=%E2%9C%93&q=is%3Aissue%20is%3Aclosed%20
[help-wanted]:https://github.com/LihanChen2004/pcd2pgm/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22
