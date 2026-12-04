import { chromium } from "playwright";

interface CheckResult {
  name: string;
  passed: boolean;
  detail: string;
}

function report(results: CheckResult[]): void {
  console.log("\n=== rebrowser-patches 验证结果 ===");
  for (const r of results) {
    const mark = r.passed ? "PASS" : "FAIL";
    console.log(`[${mark}] ${r.name}: ${r.detail}`);
  }
  const failed = results.filter((r) => !r.passed).length;
  console.log(`\n合计 ${results.length} 项，失败 ${failed} 项`);
  process.exitCode = failed > 0 ? 1 : 0;
}

async function main(): Promise<void> {
  const browser = await chromium.launch({
    headless: true,
  });
  const page = await browser.newPage();
  await page.goto("about:blank");

  const results: CheckResult[] = [];

  const webdriver = await page.evaluate(() => navigator.webdriver);
  results.push({
    name: "navigator.webdriver 隐藏",
    passed: !webdriver,
    detail: `值 = ${String(webdriver)}（期望 false 或 undefined）`,
  });

  const browserClient = await browser.newBrowserCDPSession();
  let hasAutomationFlag = false;
  let flagDetail = "";
  try {
    const commandLine = (await browserClient.send("Browser.getBrowserCommandLine")) as unknown as {
      args: string[];
    };
    hasAutomationFlag = commandLine.args.some((arg) => arg.includes("--enable-automation"));
    flagDetail = hasAutomationFlag
      ? "检测到 --enable-automation"
      : "命令行中无 --enable-automation";
  } catch (error) {
    // AI: rebrowser 移除该标志后，CDP 反而拒绝返回命令行——报错本身即补丁生效的反证
    const message = error instanceof Error ? error.message : String(error);
    if (message.includes("--enable-automation not set")) {
      flagDetail = "CDP 拒绝返回（因标志未设置）——反证补丁生效";
    } else {
      throw error;
    }
  }
  results.push({
    name: "启动参数无自动化标志",
    passed: !hasAutomationFlag,
    detail: flagDetail,
  });

  await page.evaluate(() => {
    const global = window as unknown as Record<string, unknown>;
    global.__cdpDetected = false;
    const e = new Error();
    Object.defineProperty(e, "stack", {
      get() {
        global.__cdpDetected = true;
        return "";
      },
    });
    console.log(e);
  });
  await page.waitForTimeout(300);
  const cdpLeak = await page.evaluate(
    () => (window as unknown as Record<string, unknown>).__cdpDetected === true,
  );
  results.push({
    name: "Runtime.enable 泄露",
    passed: !cdpLeak,
    detail: `stack getter 延迟触发 = ${cdpLeak}（期望 false）`,
  });

  const stackInfo = await page.evaluate(() => {
    const value = new Error("probe");
    return value.stack ?? "";
  });
  const hasUtilityScript = stackInfo.includes("UtilityScript");
  results.push({
    name: "栈名清理",
    passed: !hasUtilityScript,
    detail: hasUtilityScript
      ? "调用栈中检测到 UtilityScript 类名"
      : "调用栈中未检测到 UtilityScript 类名",
  });

  const evalStack = await page.evaluate(() => {
    return new Error("evaluate-probe").stack ?? "";
  });
  results.push({
    name: "evaluate 调用栈无库名",
    passed: !evalStack.includes("playwright") && !evalStack.includes("UtilityScript"),
    detail: evalStack.split("\n").slice(0, 2).join(" | "),
  });

  await browser.close();
  report(results);
}

main().catch((error: unknown) => {
  console.error("验证脚本执行失败:", error);
  process.exitCode = 1;
});
