from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timedelta
from typing import List, Optional
from pydantic import BaseModel, EmailStr, field_validator
from jose import JWTError, jwt
from fastapi.security import OAuth2PasswordBearer
import hashlib
import secrets
import json
import os
from pathlib import Path

# ==================== CONFIGURATION ====================

SECRET_KEY = "your-secret-key-change-this-in-production-09876543210"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

app = FastAPI(title="Blog Platform API")

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== JSON FILE STORAGE ====================

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

USERS_FILE = DATA_DIR / "users.json"
POSTS_FILE = DATA_DIR / "posts.json"

def load_data():
    """Load data from JSON files"""
    users = {}
    posts = {}
    post_counter = 1
    
    if USERS_FILE.exists():
        with open(USERS_FILE, 'r') as f:
            users = json.load(f)
    
    if POSTS_FILE.exists():
        with open(POSTS_FILE, 'r') as f:
            data = json.load(f)
            posts = data.get('posts', {})
            post_counter = data.get('post_counter', 1)
    
    return users, posts, post_counter

def save_users(users_db):
    """Save users to JSON file"""
    with open(USERS_FILE, 'w') as f:
        json.dump(users_db, f, indent=2)

def save_posts(posts_db, counter):
    """Save posts to JSON file"""
    with open(POSTS_FILE, 'w') as f:
        json.dump({
            'posts': posts_db,
            'post_counter': counter
        }, f, indent=2, default=str)

# Load data on startup
users_db, posts_db, post_counter = load_data()

# ==================== PASSWORD HASHING ====================

def hash_password(password: str) -> str:
    """Hash a password with a random salt using SHA-256"""
    salt = secrets.token_hex(16)
    pwd_hash = hashlib.sha256((password + salt).encode()).hexdigest()
    return f"{salt}${pwd_hash}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash"""
    try:
        salt, pwd_hash = hashed_password.split('$')
        return hashlib.sha256((plain_password + salt).encode()).hexdigest() == pwd_hash
    except:
        return False

# ==================== MODELS ====================

class UserCreate(BaseModel):
    email: EmailStr
    name: str
    password: str
    
    @field_validator('password')
    @classmethod
    def validate_password(cls, v):
        if len(v) < 6:
            raise ValueError('Password must be at least 6 characters')
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class User(BaseModel):
    id: str
    email: EmailStr
    name: str
    bio: Optional[str] = None


class UserUpdate(BaseModel):
    name: Optional[str] = None
    bio: Optional[str] = None


class Token(BaseModel):
    access_token: str
    token_type: str


class PostCreate(BaseModel):
    title: str
    content: str
    category: str


class PostUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    category: Optional[str] = None


class Post(BaseModel):
    id: str
    title: str
    content: str
    category: str
    author_id: str
    author_name: str
    date: datetime


# ==================== AUTH FUNCTIONS ====================

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = users_db.get(email)
    if user is None:
        raise credentials_exception
    
    return User(
        id=user["id"],
        email=user["email"],
        name=user["name"],
        bio=user.get("bio")
    )


# ==================== AUTH ROUTES ====================

@app.post("/api/register", response_model=User, status_code=status.HTTP_201_CREATED)
async def register(user: UserCreate):
    # Check if user exists
    if user.email in users_db:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Create user
    user_id = str(len(users_db) + 1)
    hashed_password = hash_password(user.password)
    
    users_db[user.email] = {
        "id": user_id,
        "email": user.email,
        "name": user.name,
        "password": hashed_password,
        "bio": None
    }
    
    # Save to file
    save_users(users_db)
    
    return User(
        id=user_id,
        email=user.email,
        name=user.name,
        bio=None
    )


@app.post("/api/login", response_model=Token)
async def login(user: UserLogin):
    # Find user
    db_user = users_db.get(user.email)
    
    if not db_user or not verify_password(user.password, db_user["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Create access token
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": db_user["email"]}, expires_delta=access_token_expires
    )
    
    return {"access_token": access_token, "token_type": "bearer"}


@app.get("/api/profile", response_model=User)
async def get_profile(current_user: User = Depends(get_current_user)):
    return current_user


@app.put("/api/profile", response_model=User)
async def update_profile(
    user_update: UserUpdate,
    current_user: User = Depends(get_current_user)
):
    user_data = users_db.get(current_user.email)
    
    if user_update.name is not None:
        user_data["name"] = user_update.name
    if user_update.bio is not None:
        user_data["bio"] = user_update.bio
    
    # Save to file
    save_users(users_db)
    
    return User(
        id=user_data["id"],
        email=user_data["email"],
        name=user_data["name"],
        bio=user_data.get("bio")
    )


# ==================== POST ROUTES ====================

@app.post("/api/posts", response_model=Post, status_code=status.HTTP_201_CREATED)
async def create_post(
    post: PostCreate,
    current_user: User = Depends(get_current_user)
):
    global post_counter
    
    post_id = str(post_counter)
    post_counter += 1
    
    new_post = {
        "id": post_id,
        "title": post.title,
        "content": post.content,
        "category": post.category,
        "author_id": current_user.id,
        "author_name": current_user.name,
        "date": datetime.utcnow().isoformat()
    }
    
    posts_db[post_id] = new_post
    
    # Save to file
    save_posts(posts_db, post_counter)
    
    return Post(**{**new_post, 'date': datetime.fromisoformat(new_post['date'])})


@app.get("/api/posts", response_model=List[Post])
async def get_posts(current_user: User = Depends(get_current_user)):
    user_posts = [
        Post(**{**post, 'date': datetime.fromisoformat(post['date']) if isinstance(post['date'], str) else post['date']})
        for post in posts_db.values()
        if post["author_id"] == current_user.id
    ]
    return user_posts


@app.get("/api/posts/{post_id}", response_model=Post)
async def get_post(
    post_id: str,
    current_user: User = Depends(get_current_user)
):
    post = posts_db.get(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    
    return Post(**{**post, 'date': datetime.fromisoformat(post['date']) if isinstance(post['date'], str) else post['date']})


@app.put("/api/posts/{post_id}", response_model=Post)
async def update_post(
    post_id: str,
    post_update: PostUpdate,
    current_user: User = Depends(get_current_user)
):
    post = posts_db.get(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    
    if post["author_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    if post_update.title is not None:
        post["title"] = post_update.title
    if post_update.content is not None:
        post["content"] = post_update.content
    if post_update.category is not None:
        post["category"] = post_update.category
    
    # Save to file
    save_posts(posts_db, post_counter)
    
    return Post(**{**post, 'date': datetime.fromisoformat(post['date']) if isinstance(post['date'], str) else post['date']})


@app.delete("/api/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_post(
    post_id: str,
    current_user: User = Depends(get_current_user)
):
    post = posts_db.get(post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    
    if post["author_id"] != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    del posts_db[post_id]
    
    # Save to file
    save_posts(posts_db, post_counter)
    
    return None


@app.get("/")
async def root():
    return {"message": "Blog Platform API is running! 🚀"}
