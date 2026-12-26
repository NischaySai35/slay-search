"""Parsing large pages in worker processes, so parallel calls do not queue behind one interpreter lock."""
import concurrent.futures as cf
import ctypes
import multiprocessing as mp
import os
import signal
import threading

import parse

BIG = 60_000
_pool, _lock = None, threading.Lock()


def _init():
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)      # PR_SET_PDEATHSIG: never outlive the server
    except (OSError, AttributeError):
        pass


def start():
    global _pool
    with _lock:
        if _pool is None:
            ctx = mp.get_context("forkserver")
            ctx.set_forkserver_preload(["parse"])
            _pool = cf.ProcessPoolExecutor(max(2, min(6, (os.cpu_count() or 2) - 1)), mp_context=ctx, initializer=_init)
            for _ in range(6):
                _pool.submit(parse.parse, "<p>warm</p>")
    return _pool


def parse_html(text, css=""):
    if len(text) < BIG or _pool is None:
        return parse.parse(text, css)
    try:
        return _pool.submit(parse.parse, text, css).result(timeout=12)
    except (cf.BrokenExecutor, cf.TimeoutError, RuntimeError, OSError):
        return parse.parse(text, css)
