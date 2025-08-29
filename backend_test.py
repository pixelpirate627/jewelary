import requests
import sys
from datetime import datetime
import json

class LuxeGemsAPITester:
    def __init__(self, base_url="https://glitz-boutique.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.token = None
        self.admin_token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.created_order_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None):
        """Run a single API test"""
        url = f"{self.api_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        if headers:
            test_headers.update(headers)
        if self.token and not headers:
            test_headers['Authorization'] = f'Bearer {self.token}'

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    if isinstance(response_data, dict) and len(str(response_data)) < 500:
                        print(f"   Response: {response_data}")
                    elif isinstance(response_data, list):
                        print(f"   Response: List with {len(response_data)} items")
                    return success, response_data
                except:
                    return success, {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Error: {response.text}")
                return False, {}

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_sample_data_initialization(self):
        """Initialize sample data"""
        success, response = self.run_test(
            "Initialize Sample Data",
            "POST",
            "init-sample-data",
            200
        )
        return success

    def test_get_categories(self):
        """Test getting categories"""
        success, response = self.run_test(
            "Get Categories",
            "GET",
            "categories",
            200
        )
        if success and isinstance(response, list) and len(response) > 0:
            print(f"   Found {len(response)} categories")
            return True
        return False

    def test_get_products(self):
        """Test getting products"""
        success, response = self.run_test(
            "Get All Products",
            "GET",
            "products",
            200
        )
        if success and isinstance(response, list) and len(response) > 0:
            print(f"   Found {len(response)} products")
            return True
        return False

    def test_get_featured_products(self):
        """Test getting featured products"""
        success, response = self.run_test(
            "Get Featured Products",
            "GET",
            "products?featured=true",
            200
        )
        if success and isinstance(response, list):
            print(f"   Found {len(response)} featured products")
            return True
        return False

    def test_user_registration(self):
        """Test user registration"""
        timestamp = datetime.now().strftime('%H%M%S')
        test_user_data = {
            "email": f"test_user_{timestamp}@luxegems.com",
            "password": "TestPass123!",
            "first_name": "Test",
            "last_name": "User",
            "phone": "555-0123",
            "address": "123 Test St",
            "city": "Test City",
            "country": "Test Country",
            "zip_code": "12345"
        }

        success, response = self.run_test(
            "User Registration",
            "POST",
            "auth/register",
            200,
            data=test_user_data
        )
        
        if success and 'token' in response:
            self.token = response['token']
            print(f"   User registered successfully with token")
            return True
        return False

    def test_user_login(self):
        """Test user login with registered user"""
        if not self.token:
            print("❌ Skipping login test - no registered user")
            return False
            
        # We'll test with a fresh login using the same credentials
        timestamp = datetime.now().strftime('%H%M%S')
        login_data = {
            "email": f"test_user_{timestamp}@luxegems.com",
            "password": "TestPass123!"
        }

        success, response = self.run_test(
            "User Login",
            "POST",
            "auth/login",
            200,
            data=login_data
        )
        
        if success and 'token' in response:
            self.token = response['token']
            return True
        return False

    def test_admin_login(self):
        """Test admin login"""
        admin_data = {
            "email": "admin@luxegems.com",
            "password": "admin123"
        }

        success, response = self.run_test(
            "Admin Login",
            "POST",
            "auth/login",
            200,
            data=admin_data
        )
        
        if success and 'token' in response and response.get('user', {}).get('is_admin'):
            self.admin_token = response['token']
            print(f"   Admin logged in successfully")
            return True
        return False

    def test_get_user_info(self):
        """Test getting current user info"""
        if not self.token:
            print("❌ Skipping user info test - no token")
            return False
            
        success, response = self.run_test(
            "Get User Info",
            "GET",
            "auth/me",
            200
        )
        return success

    def test_create_order(self):
        """Test creating an order"""
        if not self.token:
            print("❌ Skipping order creation - no token")
            return False

        # First get a product to order
        success, products = self.run_test(
            "Get Products for Order",
            "GET",
            "products?limit=1",
            200
        )
        
        if not success or not products:
            print("❌ No products available for order")
            return False

        product = products[0]
        order_data = {
            "items": [
                {
                    "product_id": product['id'],
                    "quantity": 2,
                    "price": product['price']
                }
            ],
            "shipping_address": {
                "address": "123 Test St",
                "city": "Test City",
                "country": "Test Country",
                "zip_code": "12345"
            }
        }

        success, response = self.run_test(
            "Create Order",
            "POST",
            "orders",
            200,
            data=order_data
        )
        
        if success and 'id' in response:
            self.created_order_id = response['id']
            print(f"   Order created with ID: {self.created_order_id}")
            return True
        return False

    def test_get_user_orders(self):
        """Test getting user orders"""
        if not self.token:
            print("❌ Skipping get orders - no token")
            return False
            
        success, response = self.run_test(
            "Get User Orders",
            "GET",
            "orders",
            200
        )
        
        if success and isinstance(response, list):
            print(f"   Found {len(response)} orders")
            return True
        return False

    def test_checkout_session(self):
        """Test creating checkout session"""
        if not self.token or not self.created_order_id:
            print("❌ Skipping checkout session - no token or order")
            return False

        checkout_data = {
            "order_id": self.created_order_id,
            "origin_url": self.base_url
        }

        success, response = self.run_test(
            "Create Checkout Session",
            "POST",
            "checkout/session",
            200,
            data=checkout_data
        )
        
        if success and 'checkout_url' in response and 'session_id' in response:
            print(f"   Checkout session created successfully")
            return True
        return False

    def test_admin_orders(self):
        """Test admin getting all orders"""
        if not self.admin_token:
            print("❌ Skipping admin orders test - no admin token")
            return False

        # Use admin token for this request
        headers = {'Authorization': f'Bearer {self.admin_token}'}
        success, response = self.run_test(
            "Admin Get All Orders",
            "GET",
            "admin/orders",
            200,
            headers=headers
        )
        
        if success and isinstance(response, list):
            print(f"   Admin found {len(response)} orders")
            return True
        return False

    def test_get_single_product(self):
        """Test getting a single product by ID"""
        # First get products to get an ID
        success, products = self.run_test(
            "Get Products for Single Product Test",
            "GET",
            "products?limit=1",
            200
        )
        
        if not success or not products:
            return False

        product_id = products[0]['id']
        success, response = self.run_test(
            "Get Single Product",
            "GET",
            f"products/{product_id}",
            200
        )
        
        if success and response.get('id') == product_id:
            print(f"   Retrieved product: {response.get('name')}")
            return True
        return False

def main():
    print("🚀 Starting LuxeGems API Testing...")
    print("=" * 60)
    
    tester = LuxeGemsAPITester()
    
    # Test sequence
    tests = [
        ("Sample Data Initialization", tester.test_sample_data_initialization),
        ("Get Categories", tester.test_get_categories),
        ("Get Products", tester.test_get_products),
        ("Get Featured Products", tester.test_get_featured_products),
        ("Get Single Product", tester.test_get_single_product),
        ("User Registration", tester.test_user_registration),
        ("Get User Info", tester.test_get_user_info),
        ("Admin Login", tester.test_admin_login),
        ("Create Order", tester.test_create_order),
        ("Get User Orders", tester.test_get_user_orders),
        ("Create Checkout Session", tester.test_checkout_session),
        ("Admin Get Orders", tester.test_admin_orders),
    ]
    
    print(f"\n📋 Running {len(tests)} test categories...")
    
    for test_name, test_func in tests:
        print(f"\n{'='*20} {test_name} {'='*20}")
        try:
            test_func()
        except Exception as e:
            print(f"❌ Test failed with exception: {str(e)}")
    
    # Print final results
    print(f"\n{'='*60}")
    print(f"📊 FINAL RESULTS")
    print(f"{'='*60}")
    print(f"Tests Run: {tester.tests_run}")
    print(f"Tests Passed: {tester.tests_passed}")
    print(f"Tests Failed: {tester.tests_run - tester.tests_passed}")
    print(f"Success Rate: {(tester.tests_passed/tester.tests_run*100):.1f}%" if tester.tests_run > 0 else "No tests run")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed!")
        return 0
    else:
        print("⚠️  Some tests failed - check the details above")
        return 1

if __name__ == "__main__":
    sys.exit(main())