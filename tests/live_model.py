"""Optional live integration check. Run from the root with python -m tests.live_model."""

import os
import socket
import subprocess
import sys
import tempfile
import time


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["PGMCP_HOME"] = os.path.join(folder, "lab")
        from examples.research_lab.scenario import SCHEMA, SUMMARY
        from pgmcp.config import Config
        from pgmcp.operations import Operations

        py = sys.executable
        subprocess.run([py, "manage.py", "setup", "--port", str(available_port())], check=True)
        try:
            # The model cannot access setup operations. Only this disposable fixture is seeded.
            db = "practice_lab"
            seed = Operations(Config.load(), "administrator", lambda _: True)
            seed.create_database(db)
            seed.transaction(db, SCHEMA, True)
            seed.import_data(db, "results", "scores.csv")
            seed.transaction(db, [SUMMARY], True)
            port = available_port()
            server = subprocess.Popen([py, "server.py", "--port", str(port)])
            try:
                for _ in range(160):
                    with socket.socket() as s:
                        if s.connect_ex(("127.0.0.1", port)) == 0:
                            break
                    time.sleep(0.1)
                output = subprocess.run(
                    [
                        py,
                        "agent.py",
                        "--port",
                        str(port),
                        "--database",
                        db,
                        "--focus",
                        "query",
                        "--ask",
                        "Use the query tool once. The database is practice_lab. Execute exactly this SQL: "
                        "SELECT group_id, n, mean_gain FROM learning_gains ORDER BY group_id. "
                        "Report both rows and stop.",
                    ],
                    text=True,
                    stdout=subprocess.PIPE,
                    timeout=250,
                )
                print(output.stdout)
                output.check_returncode()
                if not all(
                    x in output.stdout
                    for x in ["AI tool request query", "MCP tools/call query", '"22.0"', '"7.8"']
                ):
                    raise RuntimeError("Live model did not return the expected rows via MCP")
            finally:
                server.terminate()
                server.wait(timeout=10)
        finally:
            subprocess.run([py, "manage.py", "stop"], check=True)


if __name__ == "__main__":
    main()
