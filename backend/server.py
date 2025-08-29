from fastapi import FastAPI, APIRouter, HTTPException, Request, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone
import hashlib
import jwt
from emergentintegrations.payments.stripe.checkout import StripeCheckout, CheckoutSessionResponse, CheckoutStatusResponse, CheckoutSessionRequest

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Stripe setup
stripe_api_key = os.environ.get('STRIPE_API_KEY')

# JWT settings
JWT_SECRET = os.environ.get('JWT_SECRET', 'your-secret-key-change-in-production')
JWT_ALGORITHM = "HS256"

# Create the main app without a prefix
app = FastAPI(title="LuxeGems Jewelry E-commerce API", version="1.0.0")

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

security = HTTPBearer()

# ===== DATABASE MODELS =====

class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: EmailStr
    password_hash: str
    first_name: str
    last_name: str
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    zip_code: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_admin: bool = False

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    zip_code: Optional[str] = None

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Product(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    price: float
    category: str  # rings, necklaces, earrings, bracelets, watches
    image_url: str
    additional_images: Optional[List[str]] = []
    material: Optional[str] = None  # gold, silver, platinum, etc.
    gemstone: Optional[str] = None  # diamond, sapphire, ruby, etc.
    stock_quantity: int = 0
    is_featured: bool = False
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ProductCreate(BaseModel):
    name: str
    description: str
    price: float
    category: str
    image_url: str
    additional_images: Optional[List[str]] = []
    material: Optional[str] = None
    gemstone: Optional[str] = None
    stock_quantity: int = 0
    is_featured: bool = False

class CartItem(BaseModel):
    product_id: str
    quantity: int
    price: float

class Order(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    items: List[CartItem]
    total_amount: float
    status: str = "pending"  # pending, paid, shipped, delivered, cancelled
    payment_session_id: Optional[str] = None
    shipping_address: Dict[str, str]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class PaymentTransaction(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    order_id: str
    session_id: str
    amount: float
    currency: str = "usd"
    payment_status: str = "pending"  # pending, paid, failed, expired
    metadata: Optional[Dict[str, Any]] = {}
    user_id: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class CheckoutRequest(BaseModel):
    order_id: str
    origin_url: str

# ===== HELPER FUNCTIONS =====

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, hash: str) -> bool:
    return hash_password(password) == hash

def create_access_token(data: dict) -> str:
    return jwt.encode(data, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return {}

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user_data = await db.users.find_one({"email": payload.get("email")})
    if not user_data:
        raise HTTPException(status_code=401, detail="User not found")
    
    return User(**user_data)

# ===== AUTHENTICATION ROUTES =====

@api_router.post("/auth/register")
async def register_user(user_data: UserCreate):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Create new user
    user_dict = user_data.dict()
    user_dict["password_hash"] = hash_password(user_data.password)
    del user_dict["password"]
    
    user = User(**user_dict)
    await db.users.insert_one(user.dict())
    
    # Create access token
    token = create_access_token({"email": user.email, "user_id": user.id})
    
    return {"token": token, "user": {"id": user.id, "email": user.email, "first_name": user.first_name, "last_name": user.last_name}}

@api_router.post("/auth/login")
async def login_user(login_data: UserLogin):
    user_data = await db.users.find_one({"email": login_data.email})
    if not user_data or not verify_password(login_data.password, user_data["password_hash"]):
        raise HTTPException(status_code=400, detail="Invalid email or password")
    
    user = User(**user_data)
    token = create_access_token({"email": user.email, "user_id": user.id})
    
    return {"token": token, "user": {"id": user.id, "email": user.email, "first_name": user.first_name, "last_name": user.last_name, "is_admin": user.is_admin}}

@api_router.get("/auth/me")
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    return {"id": current_user.id, "email": current_user.email, "first_name": current_user.first_name, "last_name": current_user.last_name, "is_admin": current_user.is_admin}

# ===== PRODUCT ROUTES =====

@api_router.get("/products", response_model=List[Product])
async def get_products(category: Optional[str] = None, featured: Optional[bool] = None, limit: int = 50):
    query = {"is_active": True}
    if category:
        query["category"] = category
    if featured is not None:
        query["is_featured"] = featured
    
    products = await db.products.find(query).limit(limit).to_list(length=None)
    return [Product(**product) for product in products]

@api_router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str):
    product_data = await db.products.find_one({"id": product_id})
    if not product_data:
        raise HTTPException(status_code=404, detail="Product not found")
    return Product(**product_data)

@api_router.get("/categories")
async def get_categories():
    return [
        {"id": "rings", "name": "Rings", "description": "Engagement rings, wedding bands, and fashion rings"},
        {"id": "necklaces", "name": "Necklaces", "description": "Elegant necklaces for every occasion"},
        {"id": "earrings", "name": "Earrings", "description": "Stunning earrings to complete your look"},
        {"id": "bracelets", "name": "Bracelets", "description": "Beautiful bracelets and bangles"},
        {"id": "watches", "name": "Watches", "description": "Luxury timepieces"}
    ]

# ===== ADMIN PRODUCT ROUTES =====

@api_router.post("/admin/products", response_model=Product)
async def create_product(product_data: ProductCreate, current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    product = Product(**product_data.dict())
    await db.products.insert_one(product.dict())
    return product

@api_router.put("/admin/products/{product_id}", response_model=Product)
async def update_product(product_id: str, product_data: ProductCreate, current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    update_data = product_data.dict()
    result = await db.products.update_one({"id": product_id}, {"$set": update_data})
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    
    updated_product = await db.products.find_one({"id": product_id})
    return Product(**updated_product)

@api_router.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    result = await db.products.update_one({"id": product_id}, {"$set": {"is_active": False}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    
    return {"message": "Product deleted successfully"}

# ===== ORDER ROUTES =====

@api_router.post("/orders", response_model=Order)
async def create_order(order_data: Dict[str, Any], current_user: User = Depends(get_current_user)):
    # Calculate total and create order
    items = order_data.get("items", [])
    total_amount = 0.0
    
    for item in items:
        product_data = await db.products.find_one({"id": item["product_id"]})
        if not product_data:
            raise HTTPException(status_code=400, detail=f"Product {item['product_id']} not found")
        
        item_total = product_data["price"] * item["quantity"]
        total_amount += item_total
        item["price"] = product_data["price"]
    
    order = Order(
        user_id=current_user.id,
        items=[CartItem(**item) for item in items],
        total_amount=total_amount,
        shipping_address=order_data.get("shipping_address", {})
    )
    
    await db.orders.insert_one(order.dict())
    return order

@api_router.get("/orders", response_model=List[Order])
async def get_user_orders(current_user: User = Depends(get_current_user)):
    orders = await db.orders.find({"user_id": current_user.id}).to_list(length=None)
    return [Order(**order) for order in orders]

@api_router.get("/orders/{order_id}", response_model=Order)
async def get_order(order_id: str, current_user: User = Depends(get_current_user)):
    order_data = await db.orders.find_one({"id": order_id, "user_id": current_user.id})
    if not order_data:
        raise HTTPException(status_code=404, detail="Order not found")
    return Order(**order_data)

# ===== PAYMENT ROUTES =====

@api_router.post("/checkout/session")
async def create_checkout_session(checkout_request: CheckoutRequest, current_user: User = Depends(get_current_user)):
    # Get order details
    order_data = await db.orders.find_one({"id": checkout_request.order_id, "user_id": current_user.id})
    if not order_data:
        raise HTTPException(status_code=404, detail="Order not found")
    
    order = Order(**order_data)
    
    # Initialize Stripe checkout
    host_url = checkout_request.origin_url
    webhook_url = f"{host_url}/api/webhook/stripe"
    stripe_checkout = StripeCheckout(api_key=stripe_api_key, webhook_url=webhook_url)
    
    # Create checkout session
    success_url = f"{checkout_request.origin_url}/order-success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{checkout_request.origin_url}/cart"
    
    metadata = {
        "order_id": order.id,
        "user_id": current_user.id,
        "source": "luxegems_checkout"
    }
    
    session_request = CheckoutSessionRequest(
        amount=order.total_amount,
        currency="usd",
        success_url=success_url,
        cancel_url=cancel_url,
        metadata=metadata
    )
    
    session_response = await stripe_checkout.create_checkout_session(session_request)
    
    # Create payment transaction record
    payment_transaction = PaymentTransaction(
        order_id=order.id,
        session_id=session_response.session_id,
        amount=order.total_amount,
        currency="usd",
        payment_status="pending",
        metadata=metadata,
        user_id=current_user.id
    )
    
    await db.payment_transactions.insert_one(payment_transaction.dict())
    
    # Update order with session ID
    await db.orders.update_one(
        {"id": order.id},
        {"$set": {"payment_session_id": session_response.session_id}}
    )
    
    return {"checkout_url": session_response.url, "session_id": session_response.session_id}

@api_router.get("/checkout/status/{session_id}")
async def get_checkout_status(session_id: str, current_user: User = Depends(get_current_user)):
    # Find payment transaction
    transaction_data = await db.payment_transactions.find_one({"session_id": session_id, "user_id": current_user.id})
    if not transaction_data:
        raise HTTPException(status_code=404, detail="Payment session not found")
    
    # Initialize Stripe checkout
    stripe_checkout = StripeCheckout(api_key=stripe_api_key, webhook_url="")
    
    # Get status from Stripe
    checkout_status = await stripe_checkout.get_checkout_status(session_id)
    
    # Update payment transaction status
    update_data = {
        "payment_status": checkout_status.payment_status,
        "updated_at": datetime.now(timezone.utc)
    }
    
    await db.payment_transactions.update_one(
        {"session_id": session_id},
        {"$set": update_data}
    )
    
    # If payment is successful, update order status
    if checkout_status.payment_status == "paid":
        await db.orders.update_one(
            {"payment_session_id": session_id},
            {"$set": {"status": "paid", "updated_at": datetime.now(timezone.utc)}}
        )
    
    return {
        "status": checkout_status.status,
        "payment_status": checkout_status.payment_status,
        "amount_total": checkout_status.amount_total,
        "currency": checkout_status.currency,
        "metadata": checkout_status.metadata
    }

@api_router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    body = await request.body()
    signature = request.headers.get("Stripe-Signature")
    
    stripe_checkout = StripeCheckout(api_key=stripe_api_key, webhook_url="")
    
    try:
        webhook_response = await stripe_checkout.handle_webhook(body, signature)
        
        # Update payment transaction
        await db.payment_transactions.update_one(
            {"session_id": webhook_response.session_id},
            {"$set": {
                "payment_status": webhook_response.payment_status,
                "updated_at": datetime.now(timezone.utc)
            }}
        )
        
        # Update order status if payment successful
        if webhook_response.payment_status == "paid":
            await db.orders.update_one(
                {"payment_session_id": webhook_response.session_id},
                {"$set": {"status": "paid", "updated_at": datetime.now(timezone.utc)}}
            )
        
        return {"status": "success"}
    except Exception as e:
        logging.error(f"Webhook error: {e}")
        raise HTTPException(status_code=400, detail="Webhook processing failed")

# ===== ADMIN ROUTES =====

@api_router.get("/admin/orders", response_model=List[Order])
async def get_all_orders(current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    orders = await db.orders.find().to_list(length=None)
    return [Order(**order) for order in orders]

@api_router.put("/admin/orders/{order_id}/status")
async def update_order_status(order_id: str, status: str, current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    
    valid_statuses = ["pending", "paid", "shipped", "delivered", "cancelled"]
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail="Invalid status")
    
    result = await db.orders.update_one(
        {"id": order_id},
        {"$set": {"status": status, "updated_at": datetime.now(timezone.utc)}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Order not found")
    
    return {"message": "Order status updated successfully"}

# ===== SAMPLE DATA INITIALIZATION =====

@api_router.post("/init-sample-data")
async def initialize_sample_data():
    # Check if products already exist
    existing_products = await db.products.count_documents({})
    if existing_products > 0:
        return {"message": "Sample data already exists"}
    
    # Sample products with the jewelry images
    sample_products = [
        {
            "name": "Elegant Pearl Necklace",
            "description": "Luxurious freshwater pearl necklace in premium gift box. Perfect for special occasions.",
            "price": 299.99,
            "category": "necklaces",
            "image_url": "https://images.unsplash.com/photo-1515562141207-7a88fb7ce338?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwxfHxsdXh1cnklMjBqZXdlbHJ5fGVufDB8fHx8MTc1NjQ1NDg1OXww&ixlib=rb-4.1.0&q=85",
            "material": "Freshwater Pearls",
            "stock_quantity": 15,
            "is_featured": True
        },
        {
            "name": "Sapphire Elegance Ring",
            "description": "Stunning blue sapphire ring in 18k white gold setting. A masterpiece of craftsmanship.",
            "price": 1299.99,
            "category": "rings",
            "image_url": "https://images.unsplash.com/photo-1606623546924-a4f3ae5ea3e8?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwyfHxsdXh1cnklMjBqZXdlbHJ5fGVufDB8fHx8MTc1NjQ1NDg1OXww&ixlib=rb-4.1.0&q=85",
            "material": "18k White Gold",
            "gemstone": "Blue Sapphire",
            "stock_quantity": 8,
            "is_featured": True
        },
        {
            "name": "Classic Gold Necklace",
            "description": "Timeless gold necklace that complements any outfit. Elegant and versatile design.",
            "price": 589.99,
            "category": "necklaces",
            "image_url": "https://images.unsplash.com/photo-1616837874254-8d5aaa63e273?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHwzfHxsdXh1cnklMjBqZXdlbHJ5fGVufDB8fHx8MTc1NjQ1NDg1OXww&ixlib=rb-4.1.0&q=85",
            "material": "18k Gold",
            "stock_quantity": 12,
            "is_featured": False
        },
        {
            "name": "Crystal Drop Earrings",
            "description": "Exquisite crystal earrings with golden finish. Perfect for evening wear.",
            "price": 199.99,
            "category": "earrings",
            "image_url": "https://images.unsplash.com/photo-1610214354095-684029c14300?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Nzh8MHwxfHNlYXJjaHw0fHxsdXh1cnklMjBqZXdlbHJ5fGVufDB8fHx8MTc1NjQ1NDg1OXww&ixlib=rb-4.1.0&q=85",
            "material": "Gold Plated",
            "gemstone": "Crystal",
            "stock_quantity": 20,
            "is_featured": False
        },
        {
            "name": "Pink Sapphire Engagement Ring",
            "description": "Breathtaking pink sapphire engagement ring. A symbol of eternal love.",
            "price": 2499.99,
            "category": "rings",
            "image_url": "https://images.unsplash.com/photo-1603561591411-07134e71a2a9?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2NjZ8MHwxfHNlYXJjaHwyfHxyaW5nc3xlbnwwfHx8fDE3NTY0OTQ4NjF8MA&ixlib=rb-4.1.0&q=85",
            "material": "Platinum",
            "gemstone": "Pink Sapphire",
            "stock_quantity": 5,
            "is_featured": True
        },
        {
            "name": "Wedding Band Set",
            "description": "Matching wedding bands in luxurious gold. Perfect for couples.",
            "price": 899.99,
            "category": "rings",
            "image_url": "https://images.unsplash.com/photo-1622398925373-3f91b1e275f5?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2NjZ8MHwxfHNlYXJjaHwxfHxyaW5nc3xlbnwwfHx8fDE3NTY0OTQ4NjF8MA&ixlib=rb-4.1.0&q=85",
            "material": "18k Gold",
            "stock_quantity": 10,
            "is_featured": False
        },
        {
            "name": "Diamond Solitaire Ring",
            "description": "Classic diamond engagement ring. Timeless beauty and exceptional brilliance.",
            "price": 3499.99,
            "category": "rings",
            "image_url": "https://images.pexels.com/photos/691046/pexels-photo-691046.jpeg",
            "material": "Platinum",
            "gemstone": "Diamond",
            "stock_quantity": 3,
            "is_featured": True
        },
        {
            "name": "Layered Gold Necklace Collection",
            "description": "Set of three elegant gold necklaces for layered styling. Modern and chic.",
            "price": 449.99,
            "category": "necklaces",
            "image_url": "https://images.unsplash.com/photo-1631965004544-1762fc696476?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2NzR8MHwxfHNlYXJjaHwxfHxuZWNrbGFjZXN8ZW58MHx8fHwxNzU2NDk0ODY4fDA&ixlib=rb-4.1.0&q=85",
            "material": "14k Gold",
            "stock_quantity": 18,
            "is_featured": False
        }
    ]
    
    # Add products to database
    for product_data in sample_products:
        product = Product(**product_data)
        await db.products.insert_one(product.dict())
    
    # Create admin user
    admin_data = {
        "email": "admin@luxegems.com",
        "password_hash": hash_password("admin123"),
        "first_name": "Admin",
        "last_name": "User",
        "is_admin": True
    }
    admin_user = User(**admin_data)
    await db.users.insert_one(admin_user.dict())
    
    return {"message": "Sample data initialized successfully", "admin_email": "admin@luxegems.com", "admin_password": "admin123"}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()