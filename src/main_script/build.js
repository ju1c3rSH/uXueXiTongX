const fs = require('fs');
const path = require('path');

const ORDER = ['core', 'nav', 'video', 'pdf', 'quiz', 'main'];
const dir = path.join(__dirname, 'modules');

// 读取 build.ps1 生成的版本号，注入 script.js 头部
let version = '0.0.0';
try {
    version = fs.readFileSync(path.join(__dirname, '..', 'resources', 'version.txt'), 'utf-8').trim();
} catch {}

let output = `/* uXueXiTongX v${version} */\n`;
for (const name of ORDER) {
    output += fs.readFileSync(path.join(dir, `${name}.js`), 'utf-8');
    output += '\n\n';
}
fs.writeFileSync(path.join(__dirname, 'script.js'), output);
console.log(`Built: ${output.length} chars`);
