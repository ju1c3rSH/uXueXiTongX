function findWorkElement(innerDoc) {
    const testIframe = innerDoc.getElementById('frame_content');
    if (!testIframe) {
        console.log('[调试] 未找到 frame_content 元素');
        return null;
    }
    let testDoc;
    try {
        testDoc = testIframe.contentDocument || testIframe.contentWindow.document;
    } catch (e) {
        console.log('[调试] 获取 frame_content 的 document 失败', e);
        return null;
    }
    
    const testList = testDoc.querySelectorAll('.singleQuesId');
    if (testList.length === 0) {
        console.log('[调试] 未找到任何测试题目');
        return null;
    }
    console.log('已找到测试题目:', testList);

    const submitBtn = testDoc.querySelector('.btnSubmit');
    if (!submitBtn) {
        console.log('[调试] 未找到提交按钮');
        return null;
    }
    return { testDoc, testList , submitBtn };
}

// 选项可能带 _dx 后缀，取选项与点击必须用同一套选择器
function findOptionSpan(quesDiv, key) {
    return quesDiv.querySelector(
        `span.num_option[data="${key}"], span.num_option_dx[data="${key}"]`
    );
}

// 清空时同样要兼容两种选中态类名，否则会双选中
function clearSelection(quesDiv) {
    const checked = quesDiv.querySelectorAll(
        'span.check_answer, span.check_answer_dx'
    );
    checked.forEach(span => span.click());
}

// 必须先定位再清空：目标不存在时才不会把原答案清成空白
function applyAnswer(quesDiv, keys) {
    const targets = keys.map(k => [k, findOptionSpan(quesDiv, k)]);
    const hit = targets.filter(([, span]) => span);
    if (hit.length === 0) return 0;
    clearSelection(quesDiv);
    hit.forEach(([, span]) => span.click());
    return hit.length;
}

function autoFillAnswers(testList, answerJson) {
    if (!Array.isArray(answerJson)) {
        console.warn('autoFillAnswers: 答案不是数组，已跳过填答');
        return 0;
    }
    let filled = 0;
    answerJson.forEach(item => {
        if (!item || typeof item !== 'object') return;
        // 兼容两种字段命名：AI 管线用 question_id/answer，
        // 修补模式（answerFixes）沿用题号/答案
        const qNum = String(item["question_id"] ?? item["题号"] ?? "").trim();
        let ans = item["answer"] ?? item["答案"];
        if (ans != null && typeof ans !== "string") {
            ans = String(ans);
        }
        ans = ans == null ? '' : ans.trim().toUpperCase();
        // ERROR 占位既不能点击也会让 ans[0] 抛错，必须排除
        if (qNum === '' || ans === '' || ans === 'ERROR') {
            console.warn(`题号${qNum || '?'}答案无效(${JSON.stringify(item["answer"] ?? item["答案"])})，跳过`);
            return;
        }
        for (const quesDiv of testList) {
            const iTag = quesDiv.querySelector('i');
            if (iTag && iTag.textContent.trim() === qNum) {
                const titleSpan = quesDiv.querySelector('.newZy_TItle');
                let type = '';
                if (titleSpan) {
                    const text = titleSpan.textContent.toLowerCase();
                    if (text.includes('多选') || text.includes('mul')) type = 'multi';
                    else if (text.includes('判断') || text.includes('tru')) type = 'judge';
                    else if (text.includes('单选') || text.includes('sin')) type = 'single';
                }
                let keys = [];
                if (type === 'multi') {
                    keys = ans.includes(',')
                        ? ans.split(',').map(s => s.trim())
                        : ans.split('').map(s => s.trim());
                } else if (type === 'judge') {
                    const first = ans[0];
                    if (first === 'A' || first === '对' || first === 'T' || first === '正' || first === '√') {
                        keys = ["true"];
                    } else if (first === 'B' || first === '错' || first === 'F' || first === '误' || first === '×') {
                        keys = ["false"];
                    } else {
                        console.warn(`题号${qNum}判断题答案无法识别: ${ans}，保留原选择`);
                        return;
                    }
                } else {
                    // 单选：只取首字符，多余字符视为脏数据
                    keys = [ans[0]];
                }
                const hits = applyAnswer(quesDiv, keys.filter(Boolean));
                if (hits === 0) {
                    console.warn(`题号${qNum}未找到对应选项(${keys.join(',')})，保留原选择`);
                } else {
                    filled++;
                }
                break;
            }
        }
    });
    return filled;
}

function answerFixes(testList, answerHistory) {
    console.log('开始修补答案');
    const answerJson = []; 
    testList.forEach(quesDiv => {
        const iTag = quesDiv.querySelector('i');
        const qNum = iTag ? iTag.textContent.trim() : '';
        const qIndex = Number(qNum); // 变成数字类型
        if (!answerTable[qIndex]) {
            answerTable[qIndex] = [];
        }
        const titleSpan = quesDiv.querySelector('.newZy_TItle');
        let type = '';
        if (titleSpan) {
            if (titleSpan.textContent.includes('多选')) type = 'multi';
            else if (titleSpan.textContent.includes('判断')) type = 'judge';
            else if (titleSpan.textContent.includes('单选')) type = 'single';
        }

        if (type === 'multi') { // 多选题
            const options = quesDiv.querySelectorAll('span.num_option, span.num_option_dx');
            console.log('多选题修补之初的table:', answerTable);
            if (answerTable[qIndex].length === 0) {
                console.log('进入初始化')
                answerTable[qIndex] = Array(options.length).fill(-1);
            }
            
            if (answerHistory[qIndex]?.some(record => record.mark === 'right')) {
                answerJson.push({
                    "题号": qNum,
                    "答案": answerHistory[qIndex][0]?.answer || ""
                });
                return;
            } else if (answerHistory[qIndex]?.some(record => record.mark === 'half')) {
                const ansArr = answerHistory[qIndex]
                    .map(record => record.answer.trim())
                    .flatMap(str => str.includes(',') ? str.split(',').map(s => s.trim()) : str.split(''));
                ansArr.forEach(ch => {
                    answerTable[qIndex][ch.charCodeAt(0) - 'A'.charCodeAt(0)] = 1; 
                });
            } else {
                console.log('before修补的answerTable:', answerTable);
                const ansArr = answerHistory[qIndex]
                    .map(record => record.answer.trim())
                    .flatMap(str => str.includes(',') ? str.split(',').map(s => s.trim()) : str.split(''));
                console.log('ansArr:', ansArr);
                const filteredArr = ansArr.filter(ch => answerTable[qIndex][ch.charCodeAt(0) - 'A'.charCodeAt(0)] !== 1);
                console.log('filteredArr:', filteredArr);
                if (filteredArr.length === 1) {
                    answerTable[qIndex][filteredArr[0].charCodeAt(0) - 'A'.charCodeAt(0)] = 0;
                }
                console.log('answerTable:', answerTable);
            }
            let tryAnother = true;
            let ansStr = "";
            for (let i = 0; i < options.length; i++) {
                if (answerTable[qIndex][i] === -1) {
                    if (tryAnother) {
                        ansStr += options[i].getAttribute('data');
                        tryAnother = false; 
                    } 
                } else if (answerTable[qIndex][i] === 1) {
                    ansStr += options[i].getAttribute('data');
                }
            }
            if (ansStr.length > 0) {
                answerJson.push({
                    "题号": qNum,
                    "答案": ansStr
                });
            } else {
                console.warn(`题号${qNum}未找到任何有效答案`);
            }

        } else if (type === 'judge') { // 判断题
            const options = quesDiv.querySelectorAll('span.num_option, span.num_option_dx');
            if (answerTable[qIndex].length === 0) {
                answerTable[qIndex] = Array(options.length).fill(-1);
            }

            if (answerHistory[qIndex]?.some(record => record.mark === 'right')) {
                answerJson.push({
                    "题号": qNum,
                    "答案": answerHistory[qIndex][0]?.answer || ""
                });
                return;
            } else {
                let ansStr = answerHistory[qIndex]?.[0]?.answer || '';
                ansStr = (ansStr[0] === '对' || ansStr[0] === 'A' || String(ansStr).toLowerCase() === 'true') ? 'false' : 'true';
                if (ansStr) {
                    answerJson.push({
                        "题号": qNum,
                        "答案": ansStr
                    });
                } else {
                    console.warn(`题号${qNum}未找到任何有效答案`);
                }
            }
        } else { // 单选题
            const options = quesDiv.querySelectorAll('span.num_option, span.num_option_dx');
            if (answerTable[qIndex].length === 0) {
                answerTable[qIndex] = Array(options.length).fill(-1);
            }

            if (answerHistory[qIndex]?.some(record => record.mark === 'right')) {
                answerJson.push({
                    "题号": qNum,
                    "答案": answerHistory[qIndex][0]?.answer || ""
                });
                return;
            } else {
                let ansStr = answerHistory[qIndex]?.[0]?.answer;
                if (!ansStr) {
                    console.warn(`题号${qNum}未找到任何有效答案`);
                    return;
                }
                // 归一化为大写，避免小写答案写入无效槽位
                ansStr = String(ansStr).trim().toUpperCase();
                const table = answerTable[qIndex];
                const wrongIdx = ansStr.charCodeAt(0) - 'A'.charCodeAt(0);
                if (wrongIdx >= 0 && wrongIdx < table.length) {
                    table[wrongIdx] = 0;
                }
                // 在真实选项数范围内轮转寻找下一个未知对错的选项（不硬编码 4 个）
                let nextIdx = -1;
                for (let step = 1; step <= table.length; step++) {
                    const base = wrongIdx >= 0 ? wrongIdx : -1;
                    const idx = (base + step + table.length * 2) % table.length;
                    if (table[idx] !== 0) {
                        nextIdx = idx;
                        break;
                    }
                }
                if (nextIdx >= 0) {
                    answerJson.push({
                        "题号": qNum,
                        "答案": String.fromCharCode(nextIdx + 'A'.charCodeAt(0))
                    });
                } else {
                    console.warn(`题号${qNum}所有选项均已尝试且失败`);
                }
            }
        }
    });
    console.log('修补答案完成:', answerJson);
    return answerJson;
}


/**
 * 从题目文档提取 font-cxsecret 字体 base64。
 * @font-face 位于题目 iframe 而非顶层；跨 window 时 instanceof CSSFontFaceRule 恒为 false，须用 rule.type === 5 判断。
 * 依次尝试 CSSOM（data URI 直取、URL fetch）与 HTML 正则兜底。
 * @param {Document} doc 题目所在文档（iframe 的 document）
 * @returns {Promise<string>} base64 字符串，未找到时返回 ''
 */
async function getFontBase64(doc) {
    const FONT_FACE_RULE = 5;
    const docs = [];
    if (doc) docs.push(doc);
    if (window.document && docs.indexOf(window.document) === -1) docs.push(window.document);

    for (const d of docs) {
        try {
            for (const sheet of d.styleSheets) {
                let rules;
                try {
                    rules = sheet.cssRules;   // 跨域样式表读取会抛异常
                } catch (e) {
                    continue;
                }
                for (const rule of rules) {
                    if (!rule || rule.type !== FONT_FACE_RULE) continue;
                    const family = (rule.style.fontFamily || '')
                        .replace(/["']/g, '').trim().toLowerCase();
                    if (family !== 'font-cxsecret') continue;
                    const src = rule.style.src || '';
                    const m = src.match(/base64,([A-Za-z0-9+/=]+)/);
                    if (m) return m[1];
                    const urlM = src.match(/url\(\s*['"]?([^'")]+)['"]?\s*\)/);
                    if (urlM) {
                        const b64 = await fetchFontAsBase64(urlM[1]);
                        if (b64) return b64;
                    }
                }
            }
        } catch(e) {}

        try {
            const html = (d.documentElement && d.documentElement.outerHTML) || '';
            const blocks = html.match(/@font-face\s*\{[^}]*\}/gi) || [];
            for (const b of blocks) {
                if (!/font-cxsecret/i.test(b)) continue;
                const m = b.match(/base64,([A-Za-z0-9+/=]+)/);
                if (m) return m[1];
            }
        } catch(e) {}
    }
    return '';
}

/**
 * 抓取字体文件并转成 base64。
 * 用于 @font-face 的 src 是 URL 而非 data URI 的场景。
 */
async function fetchFontAsBase64(url) {
    try {
        const resp = await fetch(url, { credentials: 'include' });
        if (!resp.ok) return '';
        const bytes = new Uint8Array(await resp.arrayBuffer());
        let binary = '';
        const CHUNK = 0x8000;
        for (let i = 0; i < bytes.length; i += CHUNK) {
            binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
        }
        return btoa(binary);
    } catch (e) {
        return '';
    }
}

function _nodeToText(element, images) {
    if (!element) return '';
    const parts = [];
    for (const child of element.childNodes) {
        if (child.nodeType === 3) {
            parts.push(child.textContent);
        } else if (child.nodeName === 'IMG' && child.src) {
            const idx = images.length;
            images.push({ index: idx, src: child.src });
            parts.push('[' + '图片#' + idx + ']');
        } else {
            parts.push(_nodeToText(child, images));
        }
    }
    return parts.join('');
}

function extractQuizData(doc) {
    const questions = [];
    const images = [];
    for (const q of doc.querySelectorAll('.TiMu.newTiMu')) {
        const num = q.querySelector('i.fl')?.textContent.trim() ?? '';
        if (!num) {
            // 无题号的题目无法在回填阶段匹配，直接跳过避免串题
            console.warn('extractQuizData: 跳过一道无题号的题目');
            continue;
        }
        const qtype = q.querySelector('.newZy_TItle')?.textContent.trim() ?? '';
        const stem = _nodeToText(q.querySelector('.fontLabel'), images);
        const options = [...q.querySelectorAll('li')].map(li => _nodeToText(li, images));
        questions.push({ num, type: qtype, stem, options });
    }
    return { questions, images };
}
