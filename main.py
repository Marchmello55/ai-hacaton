from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form, Depends
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
import json
import os
import shutil
import uuid
from datetime import datetime, timedelta
from passlib.context import CryptContext
from jose import JWTError, jwt
import uvicorn

app = FastAPI()

# Монтирование статических файлов
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Пути к файлам
CONFIG_FILE = "visual_config.json"
USERS_FILE = "users.json"
CONTENT_FILE = "content.json"
REQUESTS_FILE = "requests.json"
SECRET_KEY = "your-secret-key-change-in-production"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Контекст для хеширования паролей
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Модель данных для настроек визуала
class VisualConfig(BaseModel):
    # Настройки фона
    bg_type: str = "circles"  # circles, lines, bars
    bg_element_count: int = 50
    bg_color1: str = "#1a1a2e"
    bg_color2: str = "#16213e"
    bg_element_color: str = "#0f3460"
    bg_image_url: str = ""  # Для фото/gif фона
    
    # Настройки центрального окна
    window_color: str = "#ffffff"
    window_opacity: float = 0.7
    window_width: float = 98.0  # Процент от ширины экрана (увеличено на 8%)
    
    # Настройки логотипа
    logo_url: str = ""
    logo_size: int = 100
    
    # Режим администратора
    admin_mode: bool = False


class User(BaseModel):
    id: str
    username: str
    hashed_password: str
    role: str  # "admin" или "user"
    avatar_url: str = ""
    description: str = ""
    created_at: str = ""


class UserCreate(BaseModel):
    username: str
    password: str
    course: str = ""


class UserLogin(BaseModel):
    username: str
    password: str


class ContentItem(BaseModel):
    id: str
    image_url: str
    description: str = ""


class ServiceRequest(BaseModel):
    id: str
    user_id: str
    username: str
    request_type: str  # "строивка", "услуга", "мониторинг"
    description: str = ""
    status: str = "pending"  # pending, approved, rejected
    created_at: str = ""


def load_json_file(filename: str, default: Any) -> Any:
    """Загрузка JSON файла"""
    if os.path.exists(filename):
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading {filename}: {e}")
    return default


def save_json_file(filename: str, data: Any):
    """Сохранение JSON файла"""
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_config() -> VisualConfig:
    """Загрузка конфигурации из файла"""
    data = load_json_file(CONFIG_FILE, {})
    return VisualConfig(**data)


def save_config(config: VisualConfig):
    """Сохранение конфигурации в файл"""
    save_json_file(CONFIG_FILE, config.dict())


def get_password_hash(password: str) -> str:
    """Хеширование пароля"""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Проверка пароля"""
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Создание JWT токена"""
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


async def get_current_user(token: str = Depends(oauth2_scheme)) -> Optional[dict]:
    """Получение текущего пользователя из токена"""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
        users = load_json_file(USERS_FILE, [])
        for user in users:
            if user["username"] == username:
                return user
        return None
    except JWTError:
        return None


@app.on_event("startup")
async def startup_event():
    """Инициализация при запуске приложения"""
    # Создание файла конфигурации по умолчанию
    if not os.path.exists(CONFIG_FILE):
        config = VisualConfig()
        save_config(config)
    
    # Создание файла пользователей по умолчанию с админом
    if not os.path.exists(USERS_FILE):
        admin_user = {
            "id": str(uuid.uuid4()),
            "username": "admin",
            "hashed_password": get_password_hash("admin123"),
            "role": "admin",
            "avatar_url": "",
            "description": "Администратор сайта",
            "created_at": datetime.now().isoformat()
        }
        save_json_file(USERS_FILE, [admin_user])
    
    # Создание файла контента по умолчанию
    if not os.path.exists(CONTENT_FILE):
        save_json_file(CONTENT_FILE, [])
    
    # Создание файла запросов по умолчанию
    if not os.path.exists(REQUESTS_FILE):
        save_json_file(REQUESTS_FILE, [])


@app.get("/", response_class=HTMLResponse)
async def get_index():
    """Отдача главной страницы"""
    if os.path.exists("index.html"):
        with open("index.html", 'r', encoding='utf-8') as f:
            return HTMLResponse(content=f.read())
    raise HTTPException(status_code=404, detail="index.html not found")


@app.get("/api/config")
async def get_config():
    """Получение текущей конфигурации"""
    config = load_config()
    return config.dict()


@app.post("/api/config")
async def update_config(config: VisualConfig, current_user: dict = Depends(get_current_user)):
    """Обновление конфигурации (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    save_config(config)
    return {"status": "success", "message": "Configuration saved"}


@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    """Загрузка файла (фото, gif, логотип)"""
    if not current_user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    
    allowed_extensions = [".png", ".jpg", ".jpeg", ".gif", ".svg"]
    file_ext = os.path.splitext(file.filename)[1].lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(status_code=400, detail="Недопустимый формат файла")
    
    filename = f"{uuid.uuid4()}{file_ext}"
    filepath = os.path.join("uploads", filename)
    
    with open(filepath, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    return {"filename": filename, "url": f"/uploads/{filename}"}


# Аутентификация
@app.post("/api/register")
async def register(user_data: UserCreate):
    """Регистрация нового пользователя"""
    users = load_json_file(USERS_FILE, [])
    
    # Проверка существования пользователя
    for user in users:
        if user["username"] == user_data.username:
            raise HTTPException(status_code=400, detail="Пользователь уже существует")
    
    # Проверка совпадения паролей (если есть подтверждение)
    if hasattr(user_data, 'password_confirm') and user_data.password != getattr(user_data, 'password_confirm'):
        raise HTTPException(status_code=400, detail="Пароли не совпадают")
    
    new_user = {
        "id": str(uuid.uuid4()),
        "username": user_data.username,
        "hashed_password": get_password_hash(user_data.password),
        "role": "user",
        "course": user_data.course,
        "avatar_url": "",
        "description": "",
        "created_at": datetime.now().isoformat()
    }
    
    users.append(new_user)
    save_json_file(USERS_FILE, users)
    
    return {"status": "success", "message": "Пользователь зарегистрирован"}


@app.post("/api/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    """Вход пользователя"""
    users = load_json_file(USERS_FILE, [])
    
    user = None
    for u in users:
        if u["username"] == form_data.username:
            user = u
            break
    
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Неверное имя пользователя или пароль")
    
    access_token = create_access_token(data={"sub": user["username"]})
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
            "avatar_url": user.get("avatar_url", ""),
            "description": user.get("description", "")
        }
    }


@app.get("/api/users")
async def get_users(current_user: dict = Depends(get_current_user)):
    """Получение списка пользователей (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    
    users = load_json_file(USERS_FILE, [])
    # Убираем хеши паролей
    safe_users = []
    for user in users:
        safe_user = {k: v for k, v in user.items() if k != "hashed_password"}
        safe_users.append(safe_user)
    
    return safe_users


@app.get("/api/users/{user_id}")
async def get_user_profile(user_id: str, current_user: dict = Depends(get_current_user)):
    """Получение профиля пользователя"""
    if not current_user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    
    users = load_json_file(USERS_FILE, [])
    
    for user in users:
        if user["id"] == user_id:
            safe_user = {k: v for k, v in user.items() if k != "hashed_password"}
            return safe_user
    
    raise HTTPException(status_code=404, detail="Пользователь не найден")


@app.post("/api/requests")
async def create_request(request_data: ServiceRequest, current_user: dict = Depends(get_current_user)):
    """Создание запроса на услугу"""
    if not current_user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    
    requests_list = load_json_file(REQUESTS_FILE, [])
    
    new_request = {
        "id": str(uuid.uuid4()),
        "user_id": current_user["id"],
        "username": current_user["username"],
        "request_type": request_data.request_type,
        "description": request_data.description,
        "status": "pending",
        "created_at": datetime.now().isoformat()
    }
    
    requests_list.append(new_request)
    save_json_file(REQUESTS_FILE, requests_list)
    
    return {"status": "success", "request": new_request}


@app.get("/api/requests")
async def get_requests(current_user: dict = Depends(get_current_user)):
    """Получение списка запросов"""
    if not current_user:
        raise HTTPException(status_code=401, detail="Требуется авторизация")
    
    requests_list = load_json_file(REQUESTS_FILE, [])
    
    # Пользователи видят только свои запросы
    if current_user.get("role") != "admin":
        requests_list = [r for r in requests_list if r["user_id"] == current_user["id"]]
    
    return requests_list


@app.post("/api/requests/{request_id}/approve")
async def approve_request(request_id: str, current_user: dict = Depends(get_current_user)):
    """Одобрение запроса (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    
    requests_list = load_json_file(REQUESTS_FILE, [])
    
    for req in requests_list:
        if req["id"] == request_id:
            req["status"] = "approved"
            save_json_file(REQUESTS_FILE, requests_list)
            return {"status": "success", "message": "Запрос одобрен"}
    
    raise HTTPException(status_code=404, detail="Запрос не найден")


@app.post("/api/requests/{request_id}/reject")
async def reject_request(request_id: str, current_user: dict = Depends(get_current_user)):
    """Отклонение запроса (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    
    requests_list = load_json_file(REQUESTS_FILE, [])
    
    for req in requests_list:
        if req["id"] == request_id:
            req["status"] = "rejected"
            save_json_file(REQUESTS_FILE, requests_list)
            return {"status": "success", "message": "Запрос отклонен"}
    
    raise HTTPException(status_code=404, detail="Запрос не найден")


# Управление контентом главной страницы
@app.get("/api/content")
async def get_content():
    """Получение контента главной страницы"""
    content = load_json_file(CONTENT_FILE, [])
    return content


@app.post("/api/content")
async def add_content(content_item: ContentItem, current_user: dict = Depends(get_current_user)):
    """Добавление контента (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    
    content = load_json_file(CONTENT_FILE, [])
    
    new_item = {
        "id": str(uuid.uuid4()),
        "image_url": content_item.image_url,
        "description": content_item.description
    }
    
    content.append(new_item)
    save_json_file(CONTENT_FILE, content)
    
    return {"status": "success", "item": new_item}


@app.delete("/api/content/{content_id}")
async def delete_content(content_id: str, current_user: dict = Depends(get_current_user)):
    """Удаление контента (только для админа)"""
    if not current_user or current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Требуется роль администратора")
    
    content = load_json_file(CONTENT_FILE, [])
    content = [item for item in content if item["id"] != content_id]
    save_json_file(CONTENT_FILE, content)
    
    return {"status": "success", "message": "Контент удален"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
