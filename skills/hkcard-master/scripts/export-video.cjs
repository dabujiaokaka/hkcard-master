const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
async function main() {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) throw Error('Usage: node export-video.cjs <HTML path or localhost URL> <output.webm>');
  if (fs.existsSync(output)) throw Error('Output already exists; use a new filename.');
  const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
  const browser = await chromium.launch({headless:true, ...(process.env.BROWSER_EXECUTABLE ? {executablePath:process.env.BROWSER_EXECUTABLE} : {})});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}, acceptDownloads:true});
    const errors=[];
    page.on('pageerror', e=>errors.push(e.message));
    page.on('dialog', d=>d.dismiss());
    await page.goto(/^https?:/.test(input) ? input : pathToFileURL(path.resolve(input)).href);
    await page.evaluate(async()=>{await document.fonts.ready; await window.visualAssetsReady;});
    const info = await page.evaluate(()=>({duration:total, width:c.width, height:c.height}));
    if (!(info.duration > 0)) throw Error('Invalid duration');
    const downloaded=page.waitForEvent('download',{timeout:Math.max(120000,info.duration*10000)});
    const failed=page.waitForFunction(()=>window.exportError,null,{timeout:Math.max(120000,info.duration*10000)}).then(async h=>{throw Error(await h.jsonValue());});
    await page.locator('#record').click();
    const download=await Promise.race([downloaded,failed]);
    await download.saveAs(path.resolve(output));
    const result=await page.evaluate(()=>window.exportResult);
    if(errors.length || !result || result.frames!==Math.round(info.duration*25) || !fs.statSync(output).size) throw Error(JSON.stringify({errors,result,info}));
    console.log(JSON.stringify({output:path.resolve(output),...info,...result}));
  } finally { await browser.close(); }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
