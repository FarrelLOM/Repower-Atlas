import uvicorn
from . import config as C
C.require()
if __name__ == "__main__":
    uvicorn.run("app.main:app", host=C.get("APP_HOST"), port=int(C.get("APP_PORT")), workers=1)
