"""Check the setup: python -m app.doctor"""
from sqlalchemy import text

from . import llm
from .db import engine
from .settings import settings


def main() -> None:
    with engine.connect() as connection:
        connection.execute(text("select 1"))
    print("database   ok,", "Postgres" if settings.postgres else "SQLite")
    if not llm.online():
        print("gemini     no GEMINI_API_KEY, the app will run in practice mode")
        return

    class Reply(llm.BaseModel):
        word: str

    for name, check in (
        (settings.gemini_model, lambda: llm.ask_model("Be brief.", "Say hello.", Reply)),
        (settings.embedding_model, lambda: llm.embed(["one", "two"])),
    ):
        try:
            check()
            print("gemini     ok,", name)
        except llm.ModelUnavailable as error:
            print("gemini     FAILED,", name, "-", error)


if __name__ == "__main__":
    main()
