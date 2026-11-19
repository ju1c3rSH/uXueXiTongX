"""流式输出的节流打印

流式响应的增量可能有上千条（每个 token 一条），
逐条打日志会把控制台、日志文件和 GUI 日志面板全部刷爆，
真正有用的信息反而被淹没。

这里按**时间片聚合**：每隔 ``interval`` 秒把缓冲区里的增量拼成整行输出一次，
行首带 ``[思考]`` / ``[回答]`` 前缀区分来源。

输出走 ``logging``，因此会同时到达：

* 控制台（``StreamHandler``）
* 日志文件（``FileHandler``）
* GUI 日志面板（``LogHandler`` 挂在 root logger 上）

用独立 logger 名 ``app.auto_answer.stream``，方便单独过滤或调级。
"""

from __future__ import annotations

import logging
import time

from ._base import STREAM_CONTENT, STREAM_REASONING

__all__ = ["StreamLogger", "STREAM_LOGGER_NAME", "DEFAULT_FLUSH_INTERVAL"]


#: 流式日志专用的 logger 名
STREAM_LOGGER_NAME: str = "app.auto_answer.stream"

#: 时间片之间的默认间隔（秒）
DEFAULT_FLUSH_INTERVAL: float = 0.5

#: 增量类型 → 日志行前缀
_LABELS: dict[str, str] = {
    STREAM_REASONING: "[思考]",
    STREAM_CONTENT: "[回答]",
}


class StreamLogger:
    """把流式增量按时间片聚合成日志行

    用法::

        printer = StreamLogger()
        provider.complete(messages, on_chunk=printer)
        printer.flush()   # 收尾，别丢掉最后不足一个时间片的增量
    """

    def __init__(
        self,
        interval: float = DEFAULT_FLUSH_INTERVAL,
        logger_name: str = STREAM_LOGGER_NAME,
    ) -> None:
        self._interval = interval
        self._logger = logging.getLogger(logger_name)
        self._buffers: dict[str, list[str]] = {
            STREAM_REASONING: [],
            STREAM_CONTENT: [],
        }
        self._last_flush = time.monotonic()

    def __call__(self, kind: str, text: str) -> None:
        """作为 Provider 的 ``on_chunk`` 回调使用"""
        if not text:
            return
        self._buffers.setdefault(kind, []).append(text)
        if time.monotonic() - self._last_flush >= self._interval:
            self.flush()

    def flush(self) -> None:
        """把缓冲区内容拼成整行输出（不足一个时间片的尾巴也在这里吐掉）"""
        for kind, label in _LABELS.items():
            chunks = self._buffers.get(kind)
            if not chunks:
                continue
            text = "".join(chunks)
            chunks.clear()
            if not text.strip():
                continue
            self._logger.info("%s %s", label, text)
        self._last_flush = time.monotonic()

    def __enter__(self) -> "StreamLogger":
        return self

    def __exit__(self, *_exc_info: object) -> None:
        """异常时也要把已收到的增量吐出来，否则失败原因就丢了"""
        self.flush()
