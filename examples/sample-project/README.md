# TASDS 示例项目

本示例只用于演示生成器的输入格式和运行方式，业务目标、范围及角色均为虚构内容，不应直接作为真实项目需求。

在仓库根目录运行：

~~~bash
python3 scripts/generate.py --config examples/sample-project/project.json --output /tmp/tasds-sample
python3 scripts/validate.py --project-dir /tmp/tasds-sample
~~~

生成器会创建项目上下文、PRD、功能/技术架构、UI/UX、数据/API、安全/NFR、任务、测试计划、追踪矩阵、审查发布和验收等草稿文档，并写入文档索引与 manifest。

真实项目使用前请替换示例配置。缺失的信息应保留为 TBD 并在需求澄清阶段确认，不要让 Agent 自行臆造。
