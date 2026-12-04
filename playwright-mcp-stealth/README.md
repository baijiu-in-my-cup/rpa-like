# 官方 Playwright MCP + rebrowser 补丁版

本目录是**官方 `@playwright/mcp` 与 rebrowser 补丁的组合部署**，用于替代无法过反爬检测的原生 `npx @playwright/mcp@latest`。

## 为什么这样组合

官方 MCP 的问题是它使用未打补丁的 `playwright-core`，导致 `Runtime.enable` 等协议层泄露被站点识别。直接对官方依赖打补丁不可行，原因经实测确认：

| 尝试 | 结果 |
|---|---|
| 对 MCP 0.0.86 的 `playwright-core@1.66.0-alpha` 执行 `rebrowser-patches patch` | 失败：无对应补丁，最接近的 1.64.1 patch 无法应用 |
| 降级到 MCP 0.0.83（`playwright-core@1.64.0-alpha`）再 patch | 失败：同样无法应用 |
| 用 npm `overrides` 替换为 drop-in 包 `rebrowser-playwright-core@1.64.102` | **成功** |

关键结论：rebrowser 的补丁是**源码级文本替换**，只对精确版本（1.64.1）有效，对任何 alpha 变体都失败。但 drop-in 包自带补丁，可通过 npm overrides 强制替换依赖树，绕过版本限制。

## 部署内容

- `@playwright/mcp@0.0.86`（官方版本，24 个工具全部保留）
- `playwright` / `playwright-core` 经 overrides 替换为 `rebrowser-*` 1.64.102
- 补丁标记检查：`coreBundle.js` 含 23 处 `REBROWSER_PATCHES`

## 验证结果（2026-12-04）

- MCP 协议握手成功，`serverInfo.version = 1.64.102`（确认加载的是补丁版）
- 24 个官方工具全部注册
- 端到端实测：`navigator.webdriver = false`，`new Error().stack` 不含 `UtilityScript`
- 官方输出能力（代码生成、accessibility snapshot、Result）全部正常

## 接入配置

在 `C:/Users/KK/.workbuddy/mcp.json` 的 `mcpServers` 中增加（与现有 `playwright-extension` 并存，不自动替换）：

```json
"playwright-stealth": {
  "type": "stdio",
  "command": "node",
  "args": [
    "D:/human-ai-co-build-project/rpa-like/playwright-mcp-stealth/node_modules/@playwright/mcp/cli.js",
    "--cdp-endpoint",
    "http://127.0.0.1:9222"
  ],
  "env": {
    "PLAYWRIGHT_BROWSERS_PATH": "D:/human-ai-co-build-project/rpa-like/ms-playwright"
  }
}
```

### 连接模式说明

`--cdp-endpoint` 连接外部 Chrome，是**明确的独立分支**，不会回退到其他模式（符合"模式显式、不隐式切换"的要求）。需先手动启动浏览器：

**直接双击 `start-chrome.bat` 即可**，它会自动启动 Chrome 并验证 CDP 端口。

等价的手动命令：

```cmd
"C:\Program Files\Google\Chrome\Application\chrome.exe" ^
  --remote-debugging-port=9222 ^
  --user-data-dir="D:\human-ai-co-build-project\rpa-like\.chrome-profile"
```

**为什么没有 `--disable-blink-features=AutomationControlled`**：实测确认手动启动的 Chrome 本来就没有 `--enable-automation` 标志，`navigator.webdriver` 默认就是 `false`。加该参数不仅多余，还会触发 Chrome 的"不受支持的命令行标记"横幅。它只在 Playwright 自己 `launch()` 时才有用（用于抵消 Playwright 自动加的 `--enable-automation`）。

Chrome 不在 PATH 中，必须用绝对路径。上述命令在 CMD 中运行（Git Bash 则去掉 `^`、写成单行）。

`.chrome-profile/` 位于项目根，专门存放这个自动化浏览器的登录态、cookies 与缓存。它已在 `.gitignore` 中排除，不会进版本控制。首次启动是空配置，需手动登录一次目标站点；之后的会话会复用登录态。

此模式同时解决三个问题：无扩展调试横幅、无受限 frame 调试器分离、保留真实登录态。Runtime.enable 修复则由补丁版 playwright-core 负责——两者独立生效。

若改用 `--extension` 模式，补丁仍生效（协议层），但会重新引入横幅与 frame 分离问题。

## 版本约束与维护风险

1. **版本跨度**：官方 MCP 0.0.86 期望 playwright 1.66.0-alpha，此处降级到 1.64.102。实测功能正常，但属于跨版本组合——Playwright 后续若新增 MCP 依赖的 API，可能不兼容。
2. **npm install 会重置**：若在此目录执行 `npm install`，overrides 会重新应用（已固化在 package.json），无需手动重打补丁。这是相对 CLI patch 方案的优势。
3. **升级需重验**：升级 `@playwright/mcp` 版本前，确认新版本依赖的 playwright 是否有对应 drop-in 包，否则需回退到 CLI patch 或接受未打补丁。

## 能力边界

补丁消除的是**协议层痕迹**：Runtime.enable、调用栈中的库名、navigator.webdriver、自动化启动参数。

针对 BOSS 的三类页面检测，需要区分清楚：

| 检测项 | 补丁版是否触发 | 原因 |
|---|---|---|
| console 计时探针 / 大对象序列化耗时比对 | 否 | 补丁关闭 Runtime.enable 后，console 参数不再被 CDP 序列化，耗时恢复正常，探针测不到异常 |
| toString / getter 篡改检测 | 否 | 补丁不向页面注入代码、不改写原生对象，没有留下可检测的篡改痕迹 |

**唯一会触发篡改检测的做法**：自己用 `addInitScript` 注入代码改写 `navigator.webdriver`、`Function.prototype.toString` 等原生对象，或安装 `playwright_stealth` 这类注入式插件。排查阶段用过的注入钩子属于此类，不要带到正式流程中。

正常使用（导航、点击、填写、读取、截图）不会触发上述检测。但补丁不覆盖行为层与网络层：操作节奏、IP 信誉、账号历史不在工具能力范围内，合规使用边界不变。
