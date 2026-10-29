/* uXueXiTongX v1.14.187 */
/**使用说明：
 * uXueXiTongX 学习通一键全自动刷课脚本
 * 
 * 功能简介：
 * - 自动识别课程树结构，自动切换章节
 * - 自动播放视频、自动回答互动题目、自动切换倍速
 * - 自动检测 PDF 文档并自动翻页
 * - 2nm的容错处理
 * 
 * 注意事项：
 * - 目前单一章节只识别第一个视频/PDF元素，可能会漏刷
 * - 仅支持学习通网页版，目前仅在FireFox验证，理论上不同浏览器均兼容（IE除外）（真有人用IE？？）
 * - 对于非视频/PDF类型的课程，脚本会尝试直接跳过
 * - 欢迎Issue反馈bug或建议，但请一定一定给出详细信息
 * 
 * 使用说明：
 * 1. 仅在学习通平台页面使用，具体用法参见README.md。
 * 2. 启动脚本后，需手动点击页面以激活脚本。
 * 3. 如需停止，刷新页面即可。
 * 4. 请勿用于商业用途或违反相关法律法规。（这坨玩意有人商用？？？）
 * 
 * 作者：unraous
 * 邮箱：unraous@qq.com
 * 日期：2025-06-16
 * 版本：v1.2.2
 */


var DEFAULT_TEST_OPTION = globalThis.LAUNCH_OPTION ?? 0;
var DEFAULT_SPEED_OPTION = globalThis.FORCE_SPEED ?? false;
var DEFAULT_SPEED = globalThis.SPEED ?? 2;

console.log('测试选项:', DEFAULT_TEST_OPTION);
console.log('强制倍速选项:', DEFAULT_SPEED_OPTION);
console.log('默认倍速:', DEFAULT_SPEED);

var POLL_INTERVAL_MS = globalThis.POLL_INTERVAL_MS ?? 100;
var DEFAULT_SLEEP_TIME = Math.floor(POLL_INTERVAL_MS * 4 + Math.random() * POLL_INTERVAL_MS * 2); // 默认延迟 = poll_interval_ms*4 ± 50%
var DEFAULT_INTERVAL_TIME = Math.max(50, Math.floor(POLL_INTERVAL_MS * 0.85)); // 默认轮询间隔 = poll_interval_ms*0.85
var DEFAULT_TRY_COUNT = globalThis.POLL_MAX_RETRY ?? 50; // 默认最大尝试次数50次

var COURSE_TREE_ID = 'coursetree'; 
var COURSE_TREE_NODE_FEATURE_CLASS = 'div.posCatalog_select';
var COURSE_TREE_NODE_TITLE_FEATURE_CLASS = 'span.posCatalog_title';
var COURSE_TREE_NODE_CURRENT_FEATURE_CLASS = 'posCatalog_active';
var COURSE_TREE_NODE_INTERACT_FEATURE_CLASS = 'span.posCatalog_name';
var COURSE_TREE_NODE_UNFINISHED_FEATURE_CLASS = '.jobUnfinishCount';

var VIDEO_IFRAME_ID = 'video';
var VIDEO_QUESTION_ID = 'ext-comp-1046'; 
var VIDEO_QUESTION_COMPLETE_ID = 'videoquiz-continue';
var VIDEO_QUESTION_SUBMITTING_ID = 'videoquiz-submitting';
var VIDEO_PLAY_FEATURE_CLASS = '.vjs-play-control';
var VIDEO_ENDED_FEATURE_CLASS = 'vjs-ended';
var VIDEO_IFRAME_FEATURE_CLASS = 'ans-insertvideo-online';
var VIDEO_LAUNCH_FEATURE_CLASS = '.vjs-big-play-button';
var VIDEO_PAUSED_FEATURE_CLASS = 'vjs-paused';
var VIDEO_MUTEBTN_FEATURE_CLASS = '.vjs-mute-control';
var VIDEO_PACELIST_FEATURE_CLASS = 'li.vjs-menu-item';
var VIDEO_HAS_LAUNCHED_FEATURE_CLASS = 'vjs-has-started';
var VIDEO_PACE_SELECTED_FEATURE_CLASS = 'vjs-menu-item-selected';
var VIDEO_QUESTION_SUBMIT_FEATURE_CLASS = '.ans-videoquiz-submit';
var VIDEO_QUESTION_RADIOS_FEATURE_CLASSES = '.tkItem_ul .ans-videoquiz-opt input[type="radio"]';
var VIDEO_QUESTION_CHECKBOXES_FEATURE_CLASSES = '.tkItem_ul .ans-videoquiz-opt input[type="checkbox"]';

var PDF_IFRAME_ID = 'panView';
var PDF_DOC_FEATURE_CLASS = 'insertdoc-online-pdf';

var IFRAME_LOADING_URL= 'about:blank';
var NEXTBTN_ID = 'prevNextFocusNext';
var OUTER_IFRAME_ID = 'iframe'; 
var INNER_COURSE_IFRAME_ID = 'iframe.ans-attach-online';
var INNER_COURSE_IFRAME_FEATURE_CLASS = 'ans-attach-online';
var IFRAME_MAIN_FEATURE_CLASS = '.content'; // 适配左右目录布局
var UNFINISHED_JOB_SELECTOR = '.ans-job-icon[aria-label="任务点未完成"]';


var allTaskDown = false; 
var courseTree = [];
var courseTreeIndex = 0;
var nextLock = false; 
var skipSign = 0;
var answerTable = []; 
var handleIframeLock = false;
var nextCooldown = false;
var videoLock = false; // 视频锁，防止多次点击播放按钮
var hasEnterdct2 = false; // 临时补丁，防止多次进入测验题目处理流程
var CONTINUE_AFTER_COMPLETION = globalThis.CONTINUE_AFTER_COMPLETION ?? false;
var _lastContinueTarget = null;

// 常驻 WebSocket 连接，天活检测标志
window._uxAlive = true;
window._uxWs = null;

function connectWebSocket() {
    if (window._uxWs && window._uxWs.readyState === WebSocket.OPEN) return;
    if (window._uxWs && window._uxWs.readyState === WebSocket.CONNECTING) return;
    try {
        window._uxWs = new WebSocket("ws://localhost:8765");
        window._uxWs.onopen = function() {
            console.log("[uX] WebSocket已连接Python端口");
            window._uxAlive = true;
        };
        window._uxWs.onerror = function(e) {
            console.warn("[uX] WebSocket连接失败", e);
        };
        window._uxWs.onclose = function() {
            console.warn("[uX] WebSocket已关闭，3秒后重连");
            window._uxWs = null;
            setTimeout(connectWebSocket, 3000);
        };
    } catch (e) {
        console.warn("[uX] WebSocket创建失败", e);
        setTimeout(connectWebSocket, 3000);
    }
}
connectWebSocket();


var _uxLastChapterText = '';

function sendConfigUpdate(data) {
    if (window._uxWs && window._uxWs.readyState === WebSocket.OPEN) {
        window._uxWs.send(JSON.stringify({
            type: 'configSync',
            payload: data
        }));
    }
}

function checkPageContext() {
    const url = location.href;
    if (url.includes('courseid=')) {
        sendConfigUpdate({
            currentUrl: url,
            historyUrl: url,
        });
    }
}

function startChapterObserver() {
    const tree = document.getElementById('coursetree');
    if (!tree) return;
    new MutationObserver(function() {
        const active = tree.querySelector('.posCatalog_active .posCatalog_name');
        if (active && active.textContent.trim() !== _uxLastChapterText) {
            _uxLastChapterText = active.textContent.trim();
            sendConfigUpdate({
                chapterTitle: _uxLastChapterText,
                currentUrl: location.href,
                historyUrl: location.href,
            });
        }
    }).observe(tree, { childList: true, subtree: true, characterData: true });
}


function getCourseTree() {
    const courseTree = [];
    const treeDiv = document.getElementById(COURSE_TREE_ID);
    if (!treeDiv) {
        console.warn(`未找到id为${COURSE_TREE_ID}的div`);
        return courseTree;
    }
    const nodes = treeDiv.querySelectorAll(COURSE_TREE_NODE_FEATURE_CLASS);
    nodes.forEach(node => {
        courseTree.push(node);
    });

    return courseTree;
}

function findCourseTree() {
    courseTree = getCourseTree();
    if (courseTree.length === 0) {
        console.error('未找到课程树, 请检查页面结构或联系作者');
    }
}

function nodeType(node) {
    const span = node.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
    if (!span) {
        console.warn('未找到span.posCatalog_name');
        const titleSpan = node.querySelector(COURSE_TREE_NODE_TITLE_FEATURE_CLASS);
        if (titleSpan) {
            console.log('使用span.posCatalog_title作为标题');
            return 'Title';
        }
        return 'Unknown';
    } else {
        if (span.onclick == null) {
            return 'Block';

        } else {
            const pending = node.querySelector('.orangeNew'); 
            if (pending) {
                return 'Pending';
            } else {
                return 'Finished';
            }
        }
    }
}

function nextCourse() {
    if (courseTreeIndex < courseTree.length) {
        return courseTree[courseTreeIndex++];
    } else {
        return null; 
    }
}

function initializeTreeIndex() {
    let node;
    courseTreeIndex = 0;
    while(node = nextCourse()) {
        if(node.classList.contains(COURSE_TREE_NODE_CURRENT_FEATURE_CLASS)) {
            console.log('已找到当前激活的课程节点:', node.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS).title);
            courseTreeIndex--;
            return node.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS).title;
        } 
    }
    console.error('初始化错误, 未找到激活的课程节点');
}

function timeSleep(time) {
    time = time + Math.floor(Math.random() * 50);
    return new Promise(resolve => setTimeout(resolve, time));
}

function waitForElement(getter, callback, interval = DEFAULT_INTERVAL_TIME, maxTry = DEFAULT_TRY_COUNT) {
    let tryCount = 0;
    let stopped = false;
    function tryFind() {
        if (stopped) return;
        let el = null;
        try {
            el = getter();
        } catch (e) {
            // 捕获 DeadObject 或跨域等异常
            console.warn('[waitForElement] getter 异常，终止本轮检测', e);
            stopped = true;
            callback(null);
            return;
        }
        if (el) {
            callback(el);
        } else if (tryCount < maxTry) {
            tryCount++;
            setTimeout(tryFind, interval);
        } else {
            callback(null);
        }
    }
    tryFind();
    // 返回一个停止函数，供外部取消
    return () => { stopped = true; };
}

function _isUnfinished(node) {
    const t = nodeType(node);
    return t === 'Unknown' || t === 'Pending';
}

function _isNavigable(node) {
    const t = nodeType(node);
    return t !== 'Block' && t !== 'Title';
}

function _advanceToValid(isValid) {
    let node = nextCourse();
    while (node && !isValid(node)) {
        const nameSpan = node.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
        const titleSpan = node.querySelector(COURSE_TREE_NODE_TITLE_FEATURE_CLASS);
        console.log('跳过不可跳转节点:', nameSpan?.title ?? titleSpan?.title ?? '未知标题');
        node = nextCourse();
    }
    return node;
}

function _scheduleChapterClick(chapterEl, cooldownMultiplier) {
    const cooldownMs = cooldownMultiplier * DEFAULT_SLEEP_TIME;
    setTimeout(() => { nextCooldown = false; console.log('章节跳转冷却结束'); }, cooldownMs);
    timeSleep(DEFAULT_SLEEP_TIME).then(() => {
        console.log('即将跳转到下一章节');
        try {
            chapterEl.click();
            console.log('已点击章节:', chapterEl.title);
        } catch (e) {
            console.warn('点击章节元素失败:', e);
        } finally {
            nextLock = false;
        }
    });
}

function continueToNextChapter() {
    if (nextLock || nextCooldown) {
        console.log('[锁] 跳转冷却中，跳过本次 continueToNextChapter');
        return;
    }
    nextLock = true;
    nextCooldown = true;
    if (CONTINUE_AFTER_COMPLETION) return continueToNextChapterLoop();
    return continueToNextChapterNormal();
}

function continueToNextChapterNormal() {
    const nextBtn = document.getElementById(NEXTBTN_ID);
    if (nextBtn) {
        if (nextBtn.style.display === 'none') {
            confirm('课程已完成');
            allTaskDown = true;
            nextLock = false;
            return;
        }
    } else {
        nextLock = false;
        throw new Error('元素缺失, 已终止');
    }

    findCourseTree();
    const currentTitle = initializeTreeIndex();
    let nextCourseNode = _advanceToValid(_isUnfinished);

    if (!nextCourseNode) {
        console.error('未找到下一个课程节点, 可能是课程已全部完成或结构异常,脚本已退出');
        allTaskDown = true;
        nextLock = false;
        return;
    }

    let nextChapter = nextCourseNode.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
    if (!nextChapter) {
        allTaskDown = true;
        nextLock = false;
        return;
    }
    console.log('正在跳转到下一课程:', nextChapter.title);

    if (currentTitle === nextChapter.title) {
        console.log('当前章节已激活，跳过');
        const aimNode = _advanceToValid(_isUnfinished);
        if (!aimNode) {
            console.error('未找到下一个课程节点');
            allTaskDown = true;
            nextLock = false;
            return;
        }
        nextChapter = aimNode.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
        console.log('循环执行完毕，正在跳转到下一课程:', nextChapter.title);
    }

    _scheduleChapterClick(nextChapter, 10);
}

function continueToNextChapterLoop() {
    findCourseTree();
    const currentTitle = initializeTreeIndex();
    let nextCourseNode = _advanceToValid(_isNavigable);

    if (!nextCourseNode) {
        console.log('续刷模式：已遍历完所有节点，回到第一章');
        courseTreeIndex = 0;
        nextCourseNode = _advanceToValid(_isNavigable);
    }

    if (!nextCourseNode) {
        console.warn('续刷模式：无可跳转章节（可能全锁定），30秒后重试');
        setTimeout(() => { nextCooldown = false; nextLock = false; }, 30000);
        return;
    }

    let nextChapter = nextCourseNode.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
    if (!nextChapter) {
        console.warn('续刷模式：下一节点缺少可点击元素，30秒后重试');
        setTimeout(() => { nextCooldown = false; nextLock = false; }, 30000);
        return;
    }
    console.log('正在跳转到下一课程:', nextChapter.title);

    if (currentTitle === nextChapter.title) {
        console.log('当前章节已激活，跳过');
        const aimNode = _advanceToValid(_isNavigable);
        if (!aimNode) {
            console.warn('续刷模式：循环后无有效节点，30秒后重试');
            setTimeout(() => { nextCooldown = false; nextLock = false; }, 30000);
            return;
        }
        nextChapter = aimNode.querySelector(COURSE_TREE_NODE_INTERACT_FEATURE_CLASS);
        console.log('循环执行完毕，正在跳转到下一课程:', nextChapter.title);
    }

    const targetId = nextChapter.getAttribute('data-id') || nextChapter.title;
    if (targetId && targetId === _lastContinueTarget) {
        const allDone = !document.querySelector(UNFINISHED_JOB_SELECTOR);
        if (allDone) {
            console.warn('循环检测：连续进入同一已完成章节，延长冷却');
            setTimeout(() => { nextCooldown = false; }, 60 * DEFAULT_SLEEP_TIME);
            nextLock = false;
            return;
        }
    }
    _lastContinueTarget = targetId;

    _scheduleChapterClick(nextChapter, 30);
}

function findOuterDoc() {
    const outerIframe = document.getElementById(OUTER_IFRAME_ID);
        if (!outerIframe) return null;
        let outerDoc;
        try {
            outerDoc = outerIframe.contentDocument || outerIframe.contentWindow.document;
        } catch (e) {
            console.warn('跨域, 无法访问iframe内容');
            return null;
        }
        if (!outerDoc) {
            console.log('[调试] 未找到 outerDoc');
            return null;
        }
        if (outerDoc.location.href === IFRAME_LOADING_URL) {
            console.log('[调试] outerDoc 仍为 about:blank,等待加载');
            return null;
        }
        console.log('已找到 outerDoc:', outerDoc);
        return outerDoc;
}

function findInnerDocs(outerDoc) {
    const innerIframes = Array.from(outerDoc.querySelectorAll('iframe')).filter(
        iframe =>
            iframe.classList?.contains(INNER_COURSE_IFRAME_FEATURE_CLASS) ||
            iframe.src?.includes('ananas/modules/work')       // 满足 src 包含特定路径
    );
    const result = [];
    console.log('开始核对');
    const needSkip = outerDoc.querySelectorAll('.ans-job-icon');
    if (needSkip?.length > 1 && innerIframes.length < needSkip.length) {
        console.warn('检测到测验题目数量小于课程内实际测验题目数量不符，将重新回调', needSkip.length, innerIframes.length);
        return null;
    }
    innerIframes.forEach(innerIframe => {
        let Type = '';
        let innerDoc;

        // 判断 iframe 类型
        if (innerIframe.classList.contains(VIDEO_IFRAME_FEATURE_CLASS)) {
            Type = 'Video';
        } else if (innerIframe.classList.contains(PDF_DOC_FEATURE_CLASS)) {
            Type = 'Pdf';
        } else if (innerIframe.src?.includes('/ananas/modules/work/')) {
            Type = 'Work';
        } else {
            Type = 'Unknown';
        }

        // 获取 innerDoc
        try {
            innerDoc = innerIframe.contentDocument || innerIframe.contentWindow.document;
            if (!innerDoc) {
                console.log('[调试] 未找到 innerDoc');
                throw new Error('innerDoc 未找到'); // 抛出异常，跳转到 catch
            }

            if (innerDoc.location.href === IFRAME_LOADING_URL) {
                console.log('[调试] innerDoc 仍为 about:blank, 等待加载');
                throw new Error('innerDoc 加载中'); 
            }
        } catch (e) {
            console.warn('[备用] 跨域, 无法访问 iframe 内容');
            return null;
        }
        result.push({ innerDoc, Type });
    });
    if (result.length === 0) {
        console.log('[调试] 尝试检测测验题目');
        // 备用手段：尝试查找 src 包含 /ananas/modules/work/ 的 iframe
        const workIframe = Array.from(outerDoc.querySelectorAll('iframe')).find(
            iframe => iframe.src?.includes('/ananas/modules/work/')
        );
        if (workIframe) {
            try {
                let workDoc;
                try {
                    workDoc = workIframe.contentDocument || workIframe.contentWindow.document;
                } catch (e) {
                    console.warn('[备用] 获取 workDoc 失败', e);
                    return null;
                }
                console.log('[备用] workDoc:', workDoc);
                if (!workDoc) {
                    console.warn('[备用] workDoc 为 null');
                    return null;
                } else if (workDoc.location.href === IFRAME_LOADING_URL) {
                    console.warn('[备用] workDoc 仍为 about:blank');
                    return null;
                } else {
                    console.log('[备用] 通过 src 查找到了 work iframe innerDoc');
                    result.push({ innerDoc: workDoc, Type: 'Work' });
                }
            } catch (e) {
                console.warn('[备用] 跨域, 无法访问 work iframe 内容');
                return null;
            }
        } else {
            console.log('[备用] 未找到 work iframe');
            return null;
        }
        
    }
    console.log('再次核对');
    if (needSkip?.length > 1 && result.length < needSkip.length) {
        console.warn('检测到测验题目数量小于课程内实际测验题目数量不符，将重新回调');
        return null;
    }
    return result;
}


function muteVideo (muteBtn) {
    if (muteBtn) {
    if (muteBtn.title === '取消静音') {
        console.log('已是静音状态，跳过');
    } else if (muteBtn.title === '静音') {
        muteBtn.click();
        console.log('已自动点击静音按钮');
    } else {
        console.warn('静音按钮的title未知:', muteBtn.title);
    }
} else {
    console.warn('未找到静音按钮元素');
}
}

function selectMenuItem(paceList) {
    // 2x > 1.5x > 1.25x
    const targets = ["2x", "1.5x", "1.25x"];
    let found = null;
    for (const speed of targets) {
        found = Array.from(paceList).find(li => li.textContent.includes(speed));
        if (found) break;
    }
    if (found) {
        found.click();
        timeSleep(DEFAULT_SLEEP_TIME).then(() => {
            if (found.classList.contains(VIDEO_PACE_SELECTED_FEATURE_CLASS)) {
                console.log('已自动选择菜单项:', found);
            } else {
                console.warn('点击后未能成功选择菜单项:', found);
            }
        });
    } else {
        console.warn('未找到目标倍速菜单项');
    }
}

// 封装成函数，参数为 video 元素
var uxRateLockedVideos = new WeakSet(); // 防止对同一视频重复注册倍速锁

function forcePlaybackRate(videoDiv, targetRate = 2.0) {
    if (!videoDiv) {
        console.warn('未找到视频元素');
        return;
    }
    const video = videoDiv.querySelector('video'); // 获取容器内的视频元素
    if (!video) {
        console.warn('视频容器内未找到 <video> 元素，跳过倍速设置');
        return;
    }
    if (uxRateLockedVideos.has(video)) {
        console.log('该视频已锁定倍速，跳过重复处理');
        return;
    }
    uxRateLockedVideos.add(video);

    console.log('当前视频为：', video);
    console.log('正在强制设置视频倍速:', video.playbackRate, '->', targetRate);
    // 1. 强制设置倍速
    video.playbackRate = targetRate;
    console.log('已强制设置视频倍速:', video.playbackRate);
    // 2. 防止被检测：重写 playbackRate 属性
    Object.defineProperty(video, 'playbackRate', {
        get: function() { return targetRate; },
        set: function(val) { /* 忽略外部设置，始终保持 targetRate */ },
        configurable: true
    });

    // 3. 拦截 addEventListener，防止外部监听 playbackratechange
    var oldAddEventListener = video.addEventListener;
    video.addEventListener = function(type, listener, options) {
        if (type === 'ratechange' || type === 'playbackratechange') {
            // 不注册外部的 ratechange 监听
            return;
        }
        return oldAddEventListener.call(this, type, listener, options);
    };

    // 4. 定时修正，防止被脚本偷偷改回去
    var intervalId = setInterval(function() {
        if (video.playbackRate !== targetRate) {
            video.playbackRate = targetRate;
        }
    }, 1000);

    // 返回一个停止修正的函数
    return function stop() {
        clearInterval(intervalId);
    };
}

// 用法示例：
// const video = document.querySelector('video');
// forcePlaybackRate(video, 2.0);
// 用法：对每个 video 调用一次即可
// const stop = forcePlaybackRate(video, 2.0);

function waitForSubmitAndContinue(innerDoc) {
    return new Promise(resolve => {
        let tries = 0;
        const maxTries = 300; // 200ms * 300 = 60s 上限
        const interval = setInterval(function() {
            tries++;
            if (tries > maxTries) {
                clearInterval(interval);
                console.warn('等待提交结果超时');
                resolve(false);
                return;
            }
            const submitting = innerDoc.getElementById(VIDEO_QUESTION_SUBMITTING_ID);
            if (submitting && submitting.style.display === 'none') {
                clearInterval(interval);
                // 检查“继续学习”按钮
                const contBtn = innerDoc.getElementById(VIDEO_QUESTION_COMPLETE_ID);
                if (contBtn && contBtn.style.display === 'block') {
                    contBtn.click();
                    let contTries = 0;
                    const contMax = 150; // 200ms * 150 = 30s 上限
                    const contInterval = setInterval(() => {
                        contTries++;
                        if (contBtn.style.display !== 'block') {
                            clearInterval(contInterval);
                            resolve(true);
                        } else if (contTries > contMax) {
                            clearInterval(contInterval);
                            console.warn('等待继续按钮消失超时，按完成处理');
                            resolve(true);
                        }
                    }, 200);
                } else {
                    resolve(false);
                }
            }
        }, 200);
    });
}

function autoQuestionDeal(target, innerDoc) {
    if (!target) {
        console.error("没有找到目标元素");
        return;
    }
    if (videoLock) {
        console.log('互动题目正在处理中，跳过重复进入');
        return;
    }
    console.log('开始处理互动题目:', target);
    videoLock = true; // 锁定视频处理，防止多次点击
    let pollCount = 0;
    const maxPoll = DEFAULT_TRY_COUNT;
    const releaseLock = () => { videoLock = false; };
    const poll = async () => {
        try {
            if (target.style.visibility === '') {
                console.log('visi has been changed:', target.style.visibility);
                const radios = innerDoc.querySelectorAll(VIDEO_QUESTION_RADIOS_FEATURE_CLASSES);
                const checkboxes = innerDoc.querySelectorAll(VIDEO_QUESTION_CHECKBOXES_FEATURE_CLASSES);

                if (checkboxes.length > 0) {
                    // 多选
                    const n = checkboxes.length;
                    for (let mask = 1; mask < (1 << n); mask++) {
                        checkboxes.forEach(cb => cb.checked = false);
                        for (let j = 0; j < n; j++) {
                            if (mask & (1 << j)) {
                                checkboxes[j].click();
                            }
                        }
                        console.log('正在提交多选题目');
                        innerDoc.querySelector(VIDEO_QUESTION_SUBMIT_FEATURE_CLASS).click();
                        const over = await waitForSubmitAndContinue(innerDoc);
                        if (over) {
                            releaseLock();
                            return;
                        }
                    }
                } else if (radios.length > 0) {
                    // 单选
                    for (const radio of radios) {
                        radio.click();
                        console.log('正在提交单选题目');
                        innerDoc.querySelector(VIDEO_QUESTION_SUBMIT_FEATURE_CLASS).click();
                        const over = await waitForSubmitAndContinue(innerDoc);
                        if (over) {
                            releaseLock();
                            return;
                        }
                    }
                }
                // 选项已试完或未找到作答元素
                releaseLock();
            } else if (pollCount < maxPoll) {
                pollCount++;
                setTimeout(poll, DEFAULT_SLEEP_TIME);
            } else {
                // 等待题目出现超时
                releaseLock();
            }
        } catch (e) {
            console.warn('autoQuestionDeal 执行异常:', e);
            releaseLock();
        }
    };
    poll();
}

function findVideoElement(innerDoc) {
    const videoDiv = innerDoc.getElementById(VIDEO_IFRAME_ID); //视频主元素
    const target = innerDoc.getElementById(VIDEO_QUESTION_ID); // 互动答题元素

    const launchBtn = innerDoc.querySelector(VIDEO_LAUNCH_FEATURE_CLASS); // 视频启动按钮
    const playControlBtn = innerDoc.querySelector(VIDEO_PLAY_FEATURE_CLASS); // 视频播放按钮
    const paceList = innerDoc.querySelectorAll(VIDEO_PACELIST_FEATURE_CLASS); // 倍速播放列表
    const muteBtn = innerDoc.querySelector(VIDEO_MUTEBTN_FEATURE_CLASS); // 静音按钮

    if (!videoDiv) {
        console.log('[调试] 未找到 video 元素');
    } else {
        console.log('该章节为video,进行参数捕获', videoDiv);
        // 优化调试输出部分

        // 使用一个通用函数处理元素检测日志
        function logElementStatus(element, name, found = true) {
            console.log(`[调试] ${found ? '找到' : '未找到'}${name}:`, element || '');
        }

        const elementsToLog = [
            { element: launchBtn, name: '播放按钮' },
            { element: playControlBtn, name: '播放控制按钮' },
            { element: target, name: '目标元素 ext-comp-1046' },
            { element: muteBtn, name: '静音按钮' },
            { element: paceList.length > 0, name: '菜单项' }
        ];

        for (const { element, name } of elementsToLog) {
            logElementStatus(element, name, !!element);
        }

        if (paceList.length > 0) {
            console.log('[调试] 菜单项:', paceList);
        }

        if (videoDiv) {
            return { innerDoc, videoDiv, launchBtn, target, playControlBtn, paceList, muteBtn };
        }
    }  
    return null;
}

async function tryStartVideo(videoDiv, launchBtn, paceList, muteBtn) {
    let tryCount = 0;
    while (!videoDiv.classList.contains(VIDEO_HAS_LAUNCHED_FEATURE_CLASS) && tryCount < 10) {
        if (launchBtn) {
            launchBtn.click();
        } else {
            console.warn('未找到启动按钮,请用户手动点击');
            break;
        }
        tryCount++;
        await timeSleep(DEFAULT_SLEEP_TIME);
    }
    await timeSleep(DEFAULT_SLEEP_TIME);
    if (DEFAULT_SPEED_OPTION) {
        forcePlaybackRate(videoDiv, DEFAULT_SPEED)
    }
    else {
        selectMenuItem(paceList); 
    } 
    muteVideo(muteBtn);
}

function autoPlayVideo(innerDoc, videoDiv, launchBtn, target, playControlBtn, paceList, muteBtn) {
    return new Promise((resolve) => {
        if (!videoDiv) {
            console.error('请求超时,请检查网络或与作者联系');
            resolve(false);
            return;
        }
        let pauseFreeze = false;
        console.log('debug successfully');
        let observer = null;
        const checkClass = () => {
            if (videoDiv.classList.contains(VIDEO_ENDED_FEATURE_CLASS)) {
                console.log('class 已包含 vjs-ended');
                observer?.disconnect();
                resolve(true);
            } else if (!videoDiv.classList.contains(VIDEO_HAS_LAUNCHED_FEATURE_CLASS)) {       
                tryStartVideo(videoDiv, launchBtn, paceList, muteBtn);
                if (target && target.style.visibility !== 'hidden') {
                            console.log('检测为互动题目,正在处理');
                            autoQuestionDeal(target, innerDoc);
                            pauseFreeze = true;
                            setTimeout(() => {
                                pauseFreeze = false; // 5秒后解除暂停冻结
                            }, 10 * DEFAULT_SLEEP_TIME);
                }
            } else if (videoDiv.classList.contains(VIDEO_PAUSED_FEATURE_CLASS)) {
                console.log('课程被暂停,正在检测原因');
                timeSleep(DEFAULT_SLEEP_TIME).then(() => {
                    if (videoDiv.classList.contains(VIDEO_PAUSED_FEATURE_CLASS)) {
                        if (videoDiv.classList.contains(VIDEO_ENDED_FEATURE_CLASS)) { //由于视频结束时有暂停属性，由于延迟会产生分支跳跃到此处的情况，此步为防止一个视频循环播放
                            return;
                        }
                        if (target && target.style.visibility !== 'hidden') {
                            console.log('检测为互动题目,正在处理');
                            autoQuestionDeal(target, innerDoc);
                            pauseFreeze = true;
                            setTimeout(() => {
                                pauseFreeze = false; // 5秒后解除暂停冻结
                            }, 10 * DEFAULT_SLEEP_TIME);
                        } else if (playControlBtn) {
                            if (!pauseFreeze) {
                                console.log('未检测到互动题目,已自动点击播放按钮');
                                let tryCount = 0;
                                const maxTry = DEFAULT_TRY_COUNT - 10;
                                const tryPlay = () => {
                                    if (!videoDiv.classList.contains(VIDEO_PAUSED_FEATURE_CLASS) || tryCount >= maxTry || videoLock) {
                                        if (tryCount >= maxTry) {
                                            console.warn('多次尝试点击播放按钮未成功，请手动处理');
                                        }
                                        return;
                                    }
                                    if (!videoLock) {
                                        playControlBtn.click();
                                    }
                                    tryCount++;
                                    setTimeout(tryPlay, DEFAULT_SLEEP_TIME);
                                };
                                tryPlay();
                            } else {
                                console.warn('暂停状态已冻结,请用户手动点击播放按钮');
                            }
                             //同时兼顾后台播放功能，因为学习通只会在你鼠标离开页面时触发一次暂停，此后无检测
                        } else {
                            console.warn('未找到播放控制按钮,请用户手动点击播放');
                        }
                    } else {
                        console.log('暂停状态已自动恢复,无需处理');
                    }
                }); 
            } else if (target && target.style.visibility !== 'hidden') {
                console.log('检测为互动题目,正在处理');
                autoQuestionDeal(target, innerDoc);
                pauseFreeze = true;
                setTimeout(() => {
                    pauseFreeze = false; // 5秒后解除暂停冻结
                }, 10 * DEFAULT_SLEEP_TIME);
            } else {
                console.log('视频正在播放中，继续检测');
            } 
        };
        observer = new MutationObserver(checkClass);
        observer.observe(videoDiv, { attributes: true, attributeFilter: ['class'] });
        checkClass();
    });
}


function findPdfElement(innerDoc) {
    const finalIframe = innerDoc.getElementById(PDF_IFRAME_ID);
    if (!finalIframe) {
        console.log('[调试] 未找到 panView 元素');
        return null;
    }
    let finalDoc;
    try {
        finalDoc = finalIframe.contentDocument || finalIframe.contentWindow.document;
    } catch (e) {
        console.log('[调试] 获取 panView 的 document 失败', e);
        return null;
    }
    
    const pdfHtml = finalDoc.documentElement;
    if (!pdfHtml) {
        console.log('[调试] 未找到 pdf 元素');
        return null;
    }

    const pdfBody = finalDoc.body;
    if (!pdfBody || !pdfBody.childNodes || pdfBody.childNodes.length === 0) {
        console.log('[调试] PDF 文档 body 为空或不存在');
        return null;
    }
    console.log('已找到 pdf 元素:', pdfHtml);
    return { pdfHtml };
}

function scrollPdfToBottom(pdfHtml, maxTries = Math.floor(DEFAULT_TRY_COUNT / 10)) { 
    return new Promise(async (resolve) => {
        let lastTop = pdfHtml.scrollTop;
        let tries = 0;
        while (tries < maxTries) {
            pdfHtml.scrollTo({
                top: pdfHtml.scrollHeight,
                behavior: 'smooth'
            });
            await timeSleep(4 * DEFAULT_SLEEP_TIME); // 等待滚动动画
            if (pdfHtml.scrollTop !== lastTop && pdfHtml.scrollTop > 0) {
                resolve(true); // 滚动成功
                return;
            }
            lastTop = pdfHtml.scrollTop;
            tries++;
        }
        resolve(false); // 多次尝试后仍未滚动
    });
}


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

// 选项元素在页面上可能带 _dx 后缀（多选/单选/判断三种题型均出现过）。
// 取选项与点选项必须用同一套选择器，否则会出现「取到选项却点不到」的静默失败。
function findOptionSpan(quesDiv, key) {
    return quesDiv.querySelector(
        `span.num_option[data="${key}"], span.num_option_dx[data="${key}"]`
    );
}

// 清除已选项。同样需兼容带/不带 _dx 的两种选中态类名，
// 否则会出现「旧答案没清掉、新答案又点上」的双选中。
function clearSelection(quesDiv) {
    const checked = quesDiv.querySelectorAll(
        'span.check_answer, span.check_answer_dx'
    );
    checked.forEach(span => span.click());
}

// 以「先定位 → 再清空 → 后点击」的顺序作答。
// 顺序很重要：若先清空再定位，当目标选项在页面上不存在时，
// 原本的作答会被清掉却无从重建，该题就从「原答案」退化为「空白」。
// 返回是否成功填答。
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
        // Python 侧在批量失败时会写入 "ERROR" 占位，此处必须显式排除：
        // 既避免把它当成合法选项去点击，也避免后续 ans[0] 抛 TypeError
        if (qNum === '' || ans === '' || ans === 'ERROR') {
            console.warn(`题号${qNum || '?'}答案无效(${JSON.stringify(item["answer"] ?? item["答案"])})，跳过`);
            return;
        }
        for (const quesDiv of testList) {
            const iTag = quesDiv.querySelector('i');
            if (iTag && iTag.textContent.trim() === qNum) {
                // 判断题型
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
                // 存在半对的答案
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
                //confirm('debug: 可能存在多选题答案修补问题，请检查控制台输出');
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


function getFontBase64() {
    for (const sheet of document.styleSheets) {
        try {
            for (const rule of sheet.cssRules) {
                if (rule instanceof CSSFontFaceRule
                    && rule.style.fontFamily === '"font-cxsecret"') {
                    const m = rule.style.src.match(/base64,([^)]+)/);
                    if (m) return m[1];
                }
            }
        } catch(e) {}
    }
    return '';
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


async function handleIframeChange(prama = DEFAULT_TEST_OPTION) { 
    if (allTaskDown) return;


    if (handleIframeLock) {
        console.log('handleIframeChange 已加锁，跳过本次调用');
        return;
    }
    handleIframeLock = true;

    // 唯一性控制，防止异步出bug（事实上确实会出很多bug）
    let firstLayerCancel = null;
    let secondLayerCancel = null;
    let thirdLayerCancel = null;
    let FourthLayerCancel = null;

    let learningFix = false;

    (function firstLayer() {  //抓取三层iframe
        if (firstLayerCancel) firstLayerCancel();
        firstLayerCancel = waitForElement(
            () => {
                if (allTaskDown) return;
                console.log('第一层回调执行');
                let outerDoc = findOuterDoc();
                const learning2 = document.getElementById('dct2');
                const learning3 = document.getElementById('dct3');
                if (learning3 && prama === 3 && !learningFix) {
                    console.log('检测到特殊页面结构，即将跳转');
                    learning2.click();
                    learningFix = true;
                    return null;
                }
                return outerDoc;
            },
            (outerDoc) => {
                // 第二层
                (function secondLayer() {
                    if (secondLayerCancel) secondLayerCancel();
                    secondLayerCancel = waitForElement(
                        () => {
                            if (allTaskDown) return;
                            console.log('第二层回调执行');
                            let innerDoc = findInnerDocs(outerDoc);
                            return innerDoc;
                        },
                        (InnerDocs = []) => {
                        (async function thirdLayer() {
                            if (!Array.isArray(InnerDocs) || InnerDocs.length === 0) {
                                console.warn('内层Docs为空，尝试跳过');
                                console.log('开始检测特殊页面结构');
                                console.log('检查是否有学习测验');
                                await timeSleep(10 * DEFAULT_SLEEP_TIME);
                                let learningTest = document.getElementById('dct2');
                                const learningTestFix = document.getElementById('dct3');
                                if (learningTestFix) {
                                    learningTest = learningTestFix;
                                }
                                if (learningTest && (prama === 1 || prama === 3) && !hasEnterdct2) {
                                    const unfinished = document.querySelector(UNFINISHED_JOB_SELECTOR);
                                    if (unfinished) {
                                        // 存在未完成任务点
                                        console.log('有未完成的任务点');
                                    } else {
                                        // 没有未完成任务点
                                        console.log('所有任务点已完成');
                                        learningTest.click();
                                        hasEnterdct2 = true;
                                        await timeSleep(DEFAULT_SLEEP_TIME);
                                        handleIframeLock = false; //
                                        await handleIframeChange(1);  
                                    }   
                                    return;
                                } else {
                                    console.log('此章节学习测验已处理');
                                    if (prama !== 2) answerTable = [];
                                    console.log('已处理完所有章节任务，准备跳转到下一章节');
                                    if (DEFAULT_TEST_OPTION !== 0) await timeSleep(25 * DEFAULT_SLEEP_TIME);
                                    const unfinished = document.querySelector(UNFINISHED_JOB_SELECTOR);
                                    if (unfinished) {
                                        // 存在未完成任务点
                                        console.log('有未完成的任务点');

                                    } else {
                                        // 没有未完成任务点
                                        console.log('所有任务点已完成');
                                        hasEnterdct2 = false;
                                        continueToNextChapter();
                                    }
                                    
                                }
                                return;
                            }
                            // 第三层
                            console.log('第三层回调执行');
                            console.log('找到的内层文档数目:', InnerDocs.length);
                            const needSkip = outerDoc.querySelectorAll('.ans-job-icon');
                            // 任务点图标未渲染时按内层文档数兜底，避免整章被误判已完成
                            const totalTasks = needSkip.length > 0 ? needSkip.length : InnerDocs.length;
                            let taskCount = 0;
                            async function runTasksSerially() {
                                for (const { innerDoc, Type } of InnerDocs) { // for...of 防错乱
                                    console.log(`处理 ${Type} 任务点...`);
                                    try {    
                                        if (taskCount >= totalTasks) {
                                            console.log('已处理完所有任务点，准备跳转到下一章节');
                                            if (Type === 'Work') prama = 0; 
                                        } else if (needSkip.length > 0 && needSkip[taskCount].getAttribute('aria-label') === '任务点已完成') {
                                            console.log('任务点已完成，跳过');
                                            if (Type === 'Work') prama = 0; 
                                        } else if (Type === 'Video') {
                                            console.log('该章节为VIDEO,进行参数捕获');
                                            await new Promise((resolve) => {
                                                if (FourthLayerCancel) FourthLayerCancel();
                                                FourthLayerCancel = waitForElement(
                                                    () => {
                                                        if (allTaskDown) return;
                                                        console.log('第四层回调执行');
                                                        return findVideoElement(innerDoc);
                                                    },
                                                    async (innerParam) => {
                                                        if (!innerParam) {
                                                            console.warn('页面异常加载，尝试跳过');
                                                            resolve();
                                                            return;
                                                        }
                                                        const { videoDiv, launchBtn, target, playControlBtn, paceList , muteBtn } = innerParam;
                                                        await autoPlayVideo(
                                                            innerDoc,
                                                            videoDiv,
                                                            launchBtn,
                                                            target,
                                                            playControlBtn,
                                                            paceList,
                                                            muteBtn
                                                        );
                                                        resolve();
                                                    }
                                                );
                                            });
                                        } else if (Type === 'Pdf') {
                                            console.log('该章节为PDF,进行参数捕获');
                                            await new Promise((resolve) => {
                                                if (thirdLayerCancel) thirdLayerCancel();
                                                thirdLayerCancel = waitForElement(
                                                    () => {
                                                        return findPdfElement(innerDoc);
                                                    },
                                                    async ({ pdfHtml } = {}) => {
                                                        if (!pdfHtml) {
                                                            console.error('请求超时, 请检查网络或与作者联系');
                                                            resolve();
                                                            return;
                                                        }
                                                        const toBottom = await scrollPdfToBottom(pdfHtml);
                                                        if (toBottom) {
                                                            console.log('PDF滚动成功！');
                                                        } else {
                                                            console.warn('PDF多次滚动无效，可能页面未加载完全');
                                                        }
                                                        await timeSleep(2 * DEFAULT_SLEEP_TIME);
                                                        console.log('章节处理完毕');
                                                        resolve();
                                                    }
                                                );
                                            });
                                        } else if (Type === 'Work') {
                                            console.log('该章节为WORK,进行参数捕获');
                                            await new Promise((resolve) => {
                                                if (thirdLayerCancel) thirdLayerCancel();
                                                thirdLayerCancel = waitForElement(
                                                    () => {
                                                        return findWorkElement(innerDoc);
                                                    },
                                                    async ({ testDoc, testList, submitBtn } = {}) => {
                                                        if (!testList || testList.length === 0) {
                                                            console.error('请求超时, 请检查网络或与作者联系');
                                                            resolve();
                                                            return;
                                                        }
                                                        console.log('已找到测试题目:', testList);
                                                        if (prama === 2) {
                                                            console.warn('检测为不及格，开始修补模式');
                                                            const answerBasicList = testDoc.querySelectorAll('.newAnswerBx');
                                                            if (answerBasicList.length === 0) {
                                                                console.warn('未找到答案列表，可能是页面加载异常');
                                                                resolve();
                                                                return;
                                                            }
                                                            let index = 0;
                                                            let answerHistory = [];
                                                            for (const answerBasic of answerBasicList) {
                                                                index++;
                                                                if (!answerHistory[index]) {
                                                                    answerHistory[index] = [];
                                                                }
                                                                const answerCon = answerBasic.querySelector('.answerCon');
                                                                let answerMark;
                                                                const wrong = answerBasic.querySelector('.marking_cuo');
                                                                const half = answerBasic.querySelector('.marking_bandui');
                                                                if (wrong) {
                                                                    answerMark = 'wrong';
                                                                } else if (half) {
                                                                    answerMark = 'half';
                                                                } else {
                                                                    answerMark = 'right';
                                                                }
                                                                answerHistory[index].push({
                                                                    answer: answerCon.textContent.trim(),
                                                                    mark: answerMark
                                                                });
                                                            }
                                                            console.log('已获取到答案历史:', answerHistory);
                                                            //confirm('[调试],已获取到答案历史，准备修补');
                                                            let answerJson = answerFixes(testList, answerHistory);
                                                            if (answerJson.length === 0) {
                                                                console.warn('修补答案失败，跳过本次提交');
                                                                resolve();
                                                                return;
                                                            }
                                                            // 以实际填入题数判断：修补结果可能因选项类名不匹配而全部落空，
                                                            // 此时提交等于交白卷，必须放弃
                                                            const filled = autoFillAnswers(testList, answerJson);
                                                            if (!filled) {
                                                                console.warn('修补答案未能填入，跳过本次提交');
                                                                resolve();
                                                                return;
                                                            }
                                                            console.log(`已自动填充 ${filled} 道题修补答案`);
                                                            resolve();
                                                            //confirm('已修补答案，准备提交');
                                                            submitBtn.click();
                                                            await timeSleep(DEFAULT_SLEEP_TIME);
                                                            const configElement = document.getElementById('workpop');
                                                            const configBtn = document.getElementById('popok');
                                                            if (configElement && window.getComputedStyle(configElement).display !== 'none') {
                                                                if (configBtn) {
                                                                    configBtn.click();
                                                                    console.log('已自动点击确定按钮');
                                                                } else {
                                                                    console.warn('未找到确定按钮');
                                                                }
                                                            }
                                                            await timeSleep(2 * DEFAULT_SLEEP_TIME);
                                                            //confirm ('已提交测试题目，等待结果');
                                                            const configContent = document.getElementById('popcontent');
                                                            if (configContent && configContent.textContent.includes('未达到及格线')) {
                                                                console.warn('检测到未及格，需重做！');
                                                                configBtn.click();
                                                                await timeSleep(DEFAULT_SLEEP_TIME);
                                                                handleIframeLock = false; //
                                                                await handleIframeChange(2); 
                                                                return;
                                                            } else {
                                                                console.log('已成功提交测试题目');
                                                                answerTable = [];
                                                                console.log('已处理完所有章节任务，准备跳转到下一章节');
                                                                await timeSleep(25 * DEFAULT_SLEEP_TIME);
                                                                const unfinished = document.querySelector(UNFINISHED_JOB_SELECTOR);
                                                                if (unfinished) {
                                                                    // 存在未完成任务点
                                                                    console.log('有未完成的任务点');
                                                                } else {
                                                                    // 没有未完成任务点
                                                                    console.log('所有任务点已完成');
                                                                    hasEnterdct2 = false;
                                                                    continueToNextChapter();
                                                                }
                                                                
                                                            }
                                                        } else if (window._uxWs && window._uxWs.readyState === WebSocket.OPEN) {
                                                            console.log('已找到题目，开始传输');
                                                            if (answerTable) answerTable = [];
                                                            const fontBase64 = (typeof getFontBase64 === 'function') ? getFontBase64() : '';
                                                            const quizPayload = (typeof extractQuizData === 'function') ? extractQuizData(testDoc) : { questions: [], images: [] };
                                                            const msg = {
                                                                type: 'quizData',
                                                                fontBase64: fontBase64,
                                                                questions: quizPayload.questions,
                                                                images: quizPayload.images
                                                            };
                                                             window._uxWs.send(JSON.stringify(msg));
                                                            const answered = await new Promise(resolve => {
                                                                let settled = false;
                                                                const ws = window._uxWs;
                                                                function settle(value) {
                                                                    if (settled) return;
                                                                    settled = true;
                                                                    clearTimeout(timer);
                                                                    ws.removeEventListener('message', onMessage);
                                                                    resolve(value);
                                                                }
                                                                // 超时兜底：避免监听器泄漏与流程永久挂起
                                                                const timer = setTimeout(() => {
                                                                    console.warn('等待答案超时，跳过本次答题提交');
                                                                    settle(false);
                                                                }, 300000);
                                                                function onMessage(event) {
                                                                    try {
                                                                        let answerJson;
                                                                        try {
                                                                            answerJson = JSON.parse(event.data);
                                                                        } catch (e) {
                                                                            // 非 JSON 消息（如心跳/调试文本）直接忽略，等待超时兜底
                                                                            console.debug('收到非JSON消息，忽略:', event.data);
                                                                            return;
                                                                        }
                                                                        if (!Array.isArray(answerJson)) return;
                                                                        // Python 侧在管线异常时回传空数组
                                                                        if (answerJson.length === 0) {
                                                                            console.warn('答案为空数组，跳过本次填答');
                                                                            settle(false);
                                                                            return;
                                                                        }
                                                                        // 以「实际填入题数」而非数组长度判断：全部为 ERROR 占位时
                                                                        // 数组非空但一题都填不上，此时提交只会交白卷
                                                                        const filled = autoFillAnswers(testList, answerJson);
                                                                        if (!filled) {
                                                                            console.warn('未能填入任何答案，放弃提交以免交白卷');
                                                                            settle(false);
                                                                            return;
                                                                        }
                                                                        console.log(`已自动填充 ${filled} 道题`);
                                                                        settle(true);
                                                                    } catch (e) {
                                                                        console.warn('处理回信时出错', e);
                                                                    }
                                                                }
                                                                ws.addEventListener('message', onMessage);
                                                            });
                                                            if (!answered) {
                                                                resolve();
                                                                return;
                                                            }
                                                            //confirm('已创建答案，准备提交');
                                                            submitBtn.click();
                                                            await timeSleep(DEFAULT_SLEEP_TIME);
                                                            const configElement = document.getElementById('workpop');
                                                            const configBtn = document.getElementById('popok');
                                                            if (configElement && window.getComputedStyle(configElement).display !== 'none') {
                                                                if (configBtn) {
                                                                    configBtn.click();
                                                                    console.log('已自动点击确定按钮');
                                                                } else {
                                                                    console.warn('未找到确定按钮');
                                                                }
                                                            }
                                                            await timeSleep(2 * DEFAULT_SLEEP_TIME);
                                                            const configContent = document.getElementById('popcontent');
                                                            if (configContent && configContent.textContent.includes('未达到及格线')) {
                                                                configBtn.click();
                                                                await timeSleep(DEFAULT_SLEEP_TIME);
                                                                console.warn('检测到未及格，需重做！');
                                                                handleIframeLock = false; 
                                                                await handleIframeChange(2); 
                                                                return;
                                                            } else {
                                                                console.log('已成功提交测试题目');
                                                                answerTable = [];
                                                                console.log('已处理完所有章节任务，准备跳转到下一章节');
                                                                await timeSleep(25 * DEFAULT_SLEEP_TIME);
                                                                const unfinished = document.querySelector(UNFINISHED_JOB_SELECTOR);
                                                                if (unfinished) {
                                                                    // 存在未完成任务点
                                                                    console.log('有未完成的任务点');
                                                                } else {
                                                                    // 没有未完成任务点
                                                                    console.log('所有任务点已完成');
                                                                    hasEnterdct2 = false;
                                                                    continueToNextChapter();
                                                                }
                                                                                                                            
                                                            }
                                                            
                                                        } else {
                                                            console.warn('WebSocket未连接，无法发送测试题目');
                                                        }

                                                    }
                                                );
                                            });
                                            
                                        }
                                    } finally {
                                        console.log(`任务点 ${taskCount + 1} / ${totalTasks} 已处理`);
                                        taskCount++;
                                    }
                                }
                                // 所有任务完成后
                                console.log('所有章节任务已完成，准备跳转到下一章节');
                                console.log('检查是否有学习测验');
                                await timeSleep(10 * DEFAULT_SLEEP_TIME);
                                let learningTest = document.getElementById('dct2');
                                const learningTestFix = document.getElementById('dct3');
                                if (learningTestFix) {
                                    learningTest = learningTestFix;
                                }
                                if (learningTest && (prama === 1 || prama === 3) && !hasEnterdct2) {
                                    const unfinished = document.querySelector(UNFINISHED_JOB_SELECTOR);
                                    if (unfinished) {
                                        // 存在未完成任务点
                                        console.warn('有未完成的任务点,尝试跳过');
                                    } else {
                                        // 没有未完成任务点
                                        console.log('所有任务点已完成');
                                         
                                    }
                                    learningTest.click();
                                    hasEnterdct2 = true;
                                    await timeSleep(DEFAULT_SLEEP_TIME);
                                    handleIframeLock = false; //
                                    await handleIframeChange(1);                                
                                } else {
                                    console.log('此章节学习测验已处理');
                                    if (prama !== 2) answerTable = [];
                                    console.log('已处理完所有章节任务，准备跳转到下一章节');
                                    if (DEFAULT_TEST_OPTION !== 0) await timeSleep(25 * DEFAULT_SLEEP_TIME);
                                    const unfinished = outerDoc.querySelector(UNFINISHED_JOB_SELECTOR);
                                    if (unfinished) {
                                        // 存在未完成任务点
                                        console.log('有未完成的任务点');
                                    } else {
                                        // 没有未完成任务点
                                        console.log('所有任务点已完成');
                                    
                                    }
                                    hasEnterdct2 = false;   
                                    continueToNextChapter();   
                                }
                            }

                            // 调用
                            runTasksSerially();
                        })();
                    }
                    );
                })();
            }
        );
    })();
}

function startScriptWithMask(mainFunc) { // 启动脚本并创建遮罩，因为只有用户主动激活主页面脚本才能正常运行
    // 创建全屏透明遮罩
    const mask = document.createElement('div');
    mask.style.position = 'fixed';
    mask.style.left = 0;
    mask.style.top = 0;
    mask.style.width = '100vw';
    mask.style.height = '100vh';
    mask.style.zIndex = 99999;
    mask.style.background = 'rgba(0,0,0,0)';
    mask.style.cursor = 'pointer';
    mask.title = '启动器';
    document.body.appendChild(mask);

    confirm('本脚本仅供学习交流使用, 请遵守相关法律法规。\n\n请先关闭浏览器的开发者工具, 点击确定后单击页面任意处以运行脚本。\n\n如果想停止脚本, 随时刷新页面即可。');

    mask.addEventListener('click', function () { 
        document.body.removeChild(mask);
        mainFunc();
    });
}

function main() {
    console.log('[uX] 脚本已启动, 开始刷课...');
    if (CONTINUE_AFTER_COMPLETION) {
        console.log('续刷模式已启用：所有章节完成后将继续循环刷课');
    }
    if (typeof checkPageContext === 'function') checkPageContext();
    if (typeof startChapterObserver === 'function') startChapterObserver();
    // 通知 Python 页面已加载
    try {
        if (window._uxWs && window._uxWs.readyState === WebSocket.OPEN) {
            window._uxWs.send(JSON.stringify({
                type: "pageReady",
                url: location.href,
                title: document.title
            }));
        }
    } catch(e) {}
    
    const leftEl = document.querySelector(IFRAME_MAIN_FEATURE_CLASS);
    if (leftEl) {
        const leftObserver = new MutationObserver(() => {
            skipSign++;
            if(skipSign % 2 === 0) {
                handleIframeLock = false; // 每次检测到变动后解锁
                handleIframeChange(3); 
            }
        });
        leftObserver.observe(leftEl, { childList: true, subtree: true });
        handleIframeChange(3);
    } else {
        console.error('未找到 class 为 lefaramt 的元素');
    }
}

Object.defineProperty(document, 'visibilityState', { get: () => 'visible', configurable: true });
Object.defineProperty(document, 'hidden', { get: () => false, configurable: true });

document.addEventListener('visibilitychange', function(e) {
    e.stopImmediatePropagation();
}, true);

window.onblur = null;
window.onfocus = null;
window.addEventListener = new Proxy(window.addEventListener, {
    apply(target, thisArg, args) {
        if (['blur', 'focus'].includes(args[0])) return;
        return Reflect.apply(target, thisArg, args);
    }
});

findCourseTree(); // 初始化课程树
initializeTreeIndex();

if (DEFAULT_SPEED_OPTION) {
    console.log('强制速度模式已开启,目前倍速为:', DEFAULT_SPEED);  
} else {
    console.log('未开启强制速度模式');
}

// 启动入口
startScriptWithMask(main);


