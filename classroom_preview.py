import argparse
from contextlib import ExitStack
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen

from issue.exchange import ClassroomExchange
from lesson.http import ClassroomApplication


def start_in_background(stack, server):
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    worker.start()
    stack.callback(worker.join)
    stack.callback(server.shutdown)


def check_pages(addresses, version):
    pages = (
        ("teacher", f"/questions?version={version}", "请选择教员读出的字"),
        ("a", "/desk", "甲提示桌"),
        ("b", "/desk", "乙提示桌"),
    )
    for role, path, text in pages:
        with urlopen(addresses[role] + path, timeout=5) as response:
            if response.status != 200 or text not in response.read().decode("utf-8"):
                raise RuntimeError(f"{role} 未打开预期的课堂页面")
    print("预览已打开原样例题版和两个提示桌", flush=True)


def serve(args):
    addresses = {}
    exchange = ClassroomExchange(addresses)
    with ExitStack() as stack:
        data_dir = args.data_dir
        if data_dir is None:
            data_dir = stack.enter_context(TemporaryDirectory(prefix="qinghe-preview-"))
        teacher = ClassroomApplication("teacher", data_dir, exchange)
        version = teacher.install_sample()
        teacher_server = stack.enter_context(teacher.server(args.port))
        addresses["teacher"] = f"http://{args.host}:{teacher_server.server_port}"
        desks = []
        for role in ("a", "b"):
            app = ClassroomApplication(role, data_dir, exchange)
            server = stack.enter_context(app.server(0))
            addresses[role] = f"http://{args.host}:{server.server_port}"
            desks.append(server)
        for server in desks:
            start_in_background(stack, server)
        if args.check:
            start_in_background(stack, teacher_server)
            check_pages(addresses, version)
        else:
            teacher_url = addresses["teacher"]
            print(f"教员台 {teacher_url}/questions?version={version}", flush=True)
            teacher_server.serve_forever()


def interrupt_on_terminate(_signal, _frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description="预览青禾听辨晚课")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8760)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--check", action="store_true", help="读取三个原课堂页面后退出")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("端口须在 0 到 65535 之间")
    signal.signal(signal.SIGTERM, interrupt_on_terminate)
    try:
        serve(args)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
