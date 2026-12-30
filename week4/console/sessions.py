"""Bounded, pull-driven sessions for the loopback-only Week 4 console."""

from multiprocessing import get_context
import secrets
import threading
from ..simulation.config import check, validate
from ..simulation.live import serve


class Worker:
    def __init__(self, c):
        ctx = get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.lock = threading.Lock()
        self.proc = ctx.Process(target=serve, args=(child, c), daemon=True)
        self.proc.start()
        child.close()

    def request(self, op, value):
        with self.lock:
            try:
                self.pipe.send((op, value))
                if self.pipe.poll(150):
                    return self.pipe.recv_bytes()
            except (OSError, EOFError):
                pass
            self.close()
            raise ValueError("实况会话已经结束，点击重新开始")

    def close(self):
        self.pipe.close()
        if self.proc.is_alive():
            self.proc.terminate()
        self.proc.join(timeout=2)


class Sessions:
    def __init__(self):
        self.workers = {}
        self.lock = threading.Lock()

    def request(self, data):
        check(isinstance(data, dict), "请指定实况操作")
        op = data.get("op")
        check(op in ("open", "next", "trace", "close", "ping"), "无效实况操作")
        token = data.get("session")
        value = data.get("task")
        if op == "trace":
            check(type(value) is int and value >= 0, "无效任务编号")
        if op == "open":
            validate(data.get("config"))
        else:
            check(isinstance(token, str), "无效实况会话")
        with self.lock:
            for k, w in list(self.workers.items()):
                if not w.proc.is_alive():
                    self.workers.pop(k).close()
            if op == "open":
                check(len(self.workers) < 4, "实况窗口过多，请先关闭闲置页面")
                token = secrets.token_hex(16)
                self.workers[token] = Worker(data["config"])
                return dict(session=token)
            if op == "close":
                worker = self.workers.pop(token, None)
                if worker:
                    worker.close()
                return {}
            worker = self.workers.get(token)
            check(worker is not None, "实况已过期，请点击重新开始")
        return worker.request(op, value)

    def shutdown(self):
        with self.lock:
            for worker in self.workers.values():
                worker.close()
            self.workers.clear()
