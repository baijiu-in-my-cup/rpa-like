# PYTHON AGENTS RULES

使用uv进行环境管理(pyproject.toml)。

开发准则：

- **根因修复，用正确逻辑直接覆盖，不要打补丁**

- **KISS编码风格，禁止使用表情以及序号说明**

## 代码风格

数据模型使用pydantic BaseModel驱动，所有字段必须用`Field(description=...)`写明含义。

使用f-string。

使用`object`而不是`Any`的TypeHints。

路径导入使用`import pathlib`。

所有 import 统一放在模块顶部，禁止在函数内部导入。

## 错误处理

禁止用 bool 或 None 表示出错，应通过异常传递错误信息。

忽略错误时必须注释说明原因。

错误日志只在 except 块中出现，raise 处禁止打日志。

## 注释

注释解释 why（业务意图、架构权衡、边界情况处理），诚实说明已知缺陷、隐含假设、未知边界。

文件头、函数、类等无需 docstring，类型标注 + 命名 + 模块设计应自解释。
