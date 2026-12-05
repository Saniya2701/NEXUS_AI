import uvicorn

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    print(f"NEXUS AI is starting at http://{settings.host}:{settings.port}")
    print("Press Ctrl+C to stop the application and the MCP server.")
    uvicorn.run("app.main:app", host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
