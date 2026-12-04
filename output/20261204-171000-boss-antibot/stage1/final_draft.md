# BOSS直聘前端反自动化机制分析报告

## 摘要

本报告记录在 Playwright 自动化环境下访问 BOSS直聘职位详情页时，页面反复自动关闭的现象排查过程。通过运行时钩子注入与前端脚本逆向，确认页面关闭由站点自身脚本主动触发，并完整还原其六类检测项、混淆算法与关页动作链。同时确认 Chrome 调试器分离是与之叠加的独立因素。报告面向技术团队内部归档，所有结论均基于实测证据与脚本源码，不含推测性断言。

## 一、现象与排查背景

在 Playwright 扩展连接的浏览器中打开目标职位详情页后，页面约 3 至 8 秒后自动变为 `about:blank` 或标签页消失。初始排查中，控制台出现 `Scripts may close only the windows that were opened by them.` 警告，容易被误读为站点脚本关窗成功的证据；实际上该警告恰恰表明浏览器**阻止**了脚本的关窗操作。

排查采用的关键方法是运行时钩子注入：通过 `addInitScript` 在页面加载前植入对 `window.close`、`Location.href` 以及 `iframe` 插入的监听器，将所有事件通过 `console.log('__DIAG__')` 输出。由于控制台日志落盘后不受页面关闭影响，这一方法能够在页面反复重载的情况下稳定捕获运行时证据。普通 `evaluate` 调用则会因页面秒关而失效。

## 二、决定性证据：调用栈溯源

诊断日志捕获到 `window.close()` 的完整调用栈，明确指向站点自身脚本：

```
at Bm       (static.zhipin.com/.../main.js:1:672427)
at ag.value (main.js:1:674397)
at ag.value (main.js:1:679578 → 679600 ×3)
at e        (main.js:1:676709)
```

日志同时揭示了一个循环重试模式：页面加载 → 创建名为 `zhipinFrame` 的 `about:blank` iframe → 加载 `about:srcdoc` → 调用 `close()` → 触发 `beforeunload` → 重新加载，每 2 至 3 秒重复一次。这解释了页面反复闪回而非稳定消失的现象。

## 三、脚本混淆机制与破解

目标脚本 `main.js` 约 831 KB，采用字符串混淆。其解码器 `L()` 定位于偏移 661345，算法分三步：

1. **字符替换**：基于替换表 `ACEFHILNOPRSUVWYZadefhklnoqruvwy013469+/=`，对每个字符索引执行 `(index - 52) % 41` 位移；
2. **逐字符异或**：以字符串 `19891636` 为密钥，对上一步结果逐字符 XOR；
3. **base64 与 UTF-8 解码**：经 `atob` 与 `TextDecoder` 还原明文。

用该算法解码 `Bm` 函数内的常量后，还原出关页动作序列：`opener` → `open('','_self')` → `close()` → `history.back()` → `document.body.innerHTML` → `location.href`，即依次清空 opener、以自身窗口重开、关闭窗口、回退历史、清空页面内容并置空地址。

## 四、六类检测项清单

脚本通过 `ag.value` 类族每 500 毫秒轮询一次检测，连续多次异常即触发关页。检测项归纳为六类：

| 类别 | 检测内容 | 触发条件 |
|------|----------|----------|
| 环境完整性 | `Location.toString()` 是否含 `[native code]`；`document`/`body`/`html` 的 `toString()` 与 `instanceof` 校验 | 原生对象被替换或包装 |
| 调试工具存在性 | `window.eruda.devTools.isShow`、`window.__vconsole` | 命中任一即触发 |
| 对象篡改检测 | 正则、`Date`、`function` 的 `toString` 被改写；`div` 的 `id` getter 被调用 | 检测到代码注入或 hook |
| 时序性能探针 | 单次 `console` 调用耗时；`console.table` 与 `console.log` 耗时比 | 耗时超过 100 ms；`table` 耗时大于 10 倍 `log` 且连续 3 次 |
| 用户行为监听 | `keydown` 拦截 F12、Ctrl+Shift+I/J/U、Ctrl+S 及 Mac 对应组合键；`visibilitychange` 多前缀兼容 | 检测到调试快捷键或可见性异常 |
| 浏览器指纹枚举 | UA 关键词：`crios`、`edge`、`edgios`、`firefox`、`qqbrowser`、`macintosh`、`trident`、`msie` | 按分支启用不同探针组合 |

值得注意的是，脚本通过隐藏的 `srcdoc` iframe（`<script>parent.__xbcw = window</script>`）获取纯净的 `console` 对象，以规避对 `console.log` 的 hook。这正是诊断日志中出现 `about:srcdoc` iframe 的原因，也解释了为何普通注入式诊断容易失败——探针专门针对 console 被改写的情况。

## 五、归因结论

页面关闭是**两个独立因素叠加**的结果：

1. **站点主动反自动化**：`main.js` 中的 `Bm` 函数与 `ag.value` 探针组主动检测浏览器自动化环境，命中后执行关页动作链。此项已由调用栈与源码解码双重证实。
2. **Chrome 调试器分离**：Chrome 不允许扩展调试含受限 URL frame 的页面，当此类 frame 加载时会分离调试器，使标签页对客户端不可用。此项由 Chrome 报错信息证实。

此前排查中曾片面偏向其中单一因素，两次实验（点击调试横幅"取消"）因同时改变调试连接与视口两个变量，无法单独区分二者。本报告的结论以解码后的实际代码为准。

## 六、实践意义与合规提示

从工程角度看，本报告提供两点可复用的方法：一是运行时钩子注入配合控制台日志，可在目标页面主动关闭的场景下仍获取运行时证据；二是字符串混淆脚本可通过定位解码器函数系统性还原，避免逐条猜测。

需要强调的是，站点部署反自动化机制属于其正当的权益保护措施。本报告的检测项清单用于理解技术现象与指导自身自动化工程的合规设计，不建议用于绕过目标站点的防护措施。涉及数据采集时，应优先采用官方接口或经授权的数据渠道，并遵守目标站点的服务条款与 robots 约定。
