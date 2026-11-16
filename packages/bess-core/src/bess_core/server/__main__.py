import argparse
import os


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("api", "worker", "migrate", "pybamm-worker", "openfoam-worker"))
    args = parser.parse_args()
    if args.service == "migrate":
        from .auth import bootstrap
        from .database import migrate

        migrate()
        bootstrap()
    elif args.service == "api":
        import uvicorn

        uvicorn.run("bess_core.server.api:app", host=os.getenv("BESS_API_HOST", "0.0.0.0"),
                    port=int(os.getenv("BESS_API_PORT", "8080")), access_log=False)
    else:
        from .jobs import work

        work("graph" if args.service == "worker" else args.service.removesuffix("-worker"))


if __name__ == "__main__":
    main()
