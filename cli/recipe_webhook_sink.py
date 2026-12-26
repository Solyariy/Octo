"""Local receiver for recipe webhooks (`make webhook-sink`): prints each delivery, checks its HMAC.

Run with:

    uv run python -m cli.recipe_webhook_sink [--port 9000] [--status 204]

Use `http://localhost:<port>/<any path>` as `callback_url` in `POST /api/recipes/parse` while the
API runs locally (`make up`). The signature is checked against `RECIPE_WEBHOOK_SECRET` from `.env`.
`--status 500` answers every delivery with an error, to watch the API's retries.
"""

import argparse
import hmac
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.recipe_module.recipe_webhook import JOB_ID_HEADER, SIGNATURE_HEADER, sign


def _handler(reply_status: int) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            expected = sign(body)
            received = self.headers.get(SIGNATURE_HEADER)
            if expected is None:
                verdict = "unsigned (RECIPE_WEBHOOK_SECRET not set)"
            elif received and hmac.compare_digest(expected, received):
                verdict = "valid"
            else:
                verdict = "INVALID"
            print(
                f"\n--- {self.path} job={self.headers.get(JOB_ID_HEADER)} signature={verdict}",
            )
            try:
                print(
                    json.dumps(
                        json.loads(body),
                        indent=2,
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
            except ValueError:
                print(body.decode(errors="replace"), flush=True)
            self.send_response(reply_status)
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--port",
        type=int,
        default=9000,
    )
    parser.add_argument(
        "--status",
        type=int,
        default=204,
        help="HTTP status to answer with",
    )
    args = parser.parse_args()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), _handler(args.status))
    print(
        f"Listening on http://localhost:{args.port}/ (answering {args.status})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
