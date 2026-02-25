"""
run.py — Entry point for the CrewSearch backend server.
Usage: python run.py
"""

import uvicorn


def main():
    print("\n" + "=" * 55)
    print("  🔍 CrewSearch — Person Discovery Pipeline")
    print("  Starting backend server...")
    print("=" * 55 + "\n")

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )


if __name__ == "__main__":
    main()
