"""Run the REST API + Swagger UI + MCP-over-HTTP server: python -m api (from backend/)."""

import argparse
from api.server import create_server
from mcp_server.tools import load_dotenv


def main() -> None:
    parser = argparse.ArgumentParser(description="autoTicketer REST API & Swagger server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    load_dotenv()
    server = create_server(host=args.host, port=args.port)
    print(f"autoTicketer API running at http://{args.host}:{args.port}")
    print(f"  Swagger UI : http://{args.host}:{args.port}/docs")
    print(f"  OpenAPI    : http://{args.host}:{args.port}/openapi.json")
    print(f"  MCP HTTP   : http://{args.host}:{args.port}/mcp")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
