"""主程序模块"""

__all__: list[str] = [
    "TaskManager",
]

import inspect
import itertools
import logging
from collections.abc import Callable
from typing import Any

from PyQt5.QtCore import QObject, QThread, pyqtSignal, pyqtSlot

from ._config_manager import Configuration
from ._driver_manager import CourseHandler


class TaskExecutor(QObject):
    """业务执行器类, 运行在独立线程中, 负责业务的注册和执行。"""

    def __init__(self, parent=None, finish: Callable[[int, object], Any] = lambda _, __: None,
                 error_signal: pyqtSignal | None = None):
        super().__init__(parent)
        self._task_registry: dict[str, object] = {}
        self._finish: Callable[[int, object], Any] | None = finish
        self._error_signal: pyqtSignal | None = error_signal

        self._register_tasks()
        logging.info("已注册业务列表: %s", list(self._task_registry.keys()))

    def _register_tasks(self) -> None:
        """注册所有业务类的方法到任务列表"""
        handlers: list[object] = [
            Configuration(),
            CourseHandler(
                on_error=lambda msg: self._error_signal.emit(msg)
                if self._error_signal else None
            ),
        ]
        for handler in handlers:
            for name, _ in inspect.getmembers(handler, predicate=inspect.ismethod):
                if not name.startswith('_'):
                    if name in self._task_registry:
                        logging.warning("业务%s已存在, 原有业务将被覆盖", name)
                    self._task_registry[name] = handler

    @pyqtSlot(int, str, list)
    def exec(self, job_id: int, task_name: str, args: list) -> None:
        """执行指定业务"""
        handler = self._task_registry.get(task_name)
        result: Any = None
        if handler is None:
            logging.error("未找到业务%s", task_name)
        else:
            try:
                task_method = getattr(handler, task_name)
                result = task_method(*args)
            except Exception:
                logging.exception("执行业务 '%s' 时发生异常", task_name)

        if self._finish:
            self._finish(job_id, result)

    def shutdown(self) -> None:
        """关闭业务执行器, 释放资源"""
        self.exec(0, "driver_quit", [])
        self._task_registry.clear()
        self._finish = None
        logging.info("业务执行器已关闭, 业务列表已清空。")



class TaskManager(QObject):
    """业务管理器, 负责管理工作线程和业务分发"""
    finished: pyqtSignal = pyqtSignal(int, object)
    _execute: pyqtSignal = pyqtSignal(int, str, list)  # jobId, taskName, args
    error_emitted: pyqtSignal = pyqtSignal(str)  # async error from handlers

    def __init__(self, parent=None):
        super().__init__(parent)
        self._job_id_counter = itertools.count(1)
        self._thread = QThread()
        self._executor = TaskExecutor(finish=self.on_finished,
                                      error_signal=self.error_emitted)

        self._executor.moveToThread(self._thread)
        self._execute.connect(self._executor.exec)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()
        self._results: dict[int, object] = {}

    @pyqtSlot(str, list, result=int)
    def dispatch(self, task_name: str, args: list) -> int:
        """分发业务到工作线程并返回业务ID（线程不可用时返回 -1）"""
        job_id = next(self._job_id_counter)
        logging.info("执行业务 '%s' (ID: %d)", task_name, job_id)
        if self._thread.isRunning():
            self._execute.emit(job_id, task_name, args)
        else:
            logging.error("工作线程未启动, 任务 '%s' 未派发", task_name)
            return -1
        return job_id

    @pyqtSlot(int, object)
    def on_finished(self, job_id: int, result: object) -> None:
        """业务完成回调"""
        logging.info("业务(ID: %d)完成, 返回值: %s", job_id, result)
        self._results[job_id] = result
        self.finished.emit(job_id, result)

    @pyqtSlot(int, result=str)
    def get_result(self, job_id: int) -> str:
        """获取指定ID的业务结果"""
        result = self._results.pop(job_id, "")
        logging.info("获取业务(ID: %d)结果: %s",
            job_id,
            str(result)
        )
        return str(result)

    def close(self) -> None:
        """清理工作线程和业务执行器"""
        # 将 driver_quit 经信号投递到工作线程执行（直接调用会在 GUI 主线程同步跑网络 I/O 导致退出时卡顿）
        self._execute.emit(0, "driver_quit", [])
        self._thread.quit()
        self._thread.wait(15000)
        logging.info("程序已退出")
