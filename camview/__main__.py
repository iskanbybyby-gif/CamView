import argparse
import sys

from .server import load_config, make_server


def main(argv=None):
    ap = argparse.ArgumentParser(prog="camview", description="Web viewer for HTTP cameras and recordings")
    ap.add_argument("--config", default="config.json", help="path to config.json (default: config.json)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on; 0.0.0.0 opens it to your whole network (no password!)")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args(argv)
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as e:
        sys.exit(f"config error: {e}")
    server = make_server(config, args.host, args.port)
    print(f"CamView: http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
          f"  ({len(config['cameras'])} cameras, recordings: {config['recordings_dir'] or 'off'})  Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
