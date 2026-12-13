"""Demo setup script - Creates a demo user for testing."""
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from auth import auth_service

def create_demo_user():
    """Create a demo user for testing all authentication methods."""
    try:
        # Check if demo user already exists
        user = auth_service.get_user_by_email("demo@recruitai.com")
        if user:
            print(f"Demo user already exists: {user.email}")
            print(f"User ID: {user.user_id}")
            print(f"Role: {user.role}")
            return user
        
        # Create demo user
        print("Creating demo user...")
        user = auth_service.create_user(
            email="demo@recruitai.com",
            password="demo123",
            name="Demo User",
            role="admin",
        )
        
        print(f"Demo user created successfully!")
        print(f"Email: demo@recruitai.com")
        print(f"Password: demo123")
        print(f"User ID: {user.user_id}")
        print(f"Role: {user.role}")
        
        # Register a PIN for demo
        from auth.biometric_service import biometric_service
        try:
            biometric_service.register_pin(user.user_id, "123456")
            print(f"PIN registered: 123456")
        except Exception as e:
            print(f"PIN already registered or error: {e}")
        
        return user
        
    except Exception as e:
        print(f"Error creating demo user: {e}")
        return None

if __name__ == "__main__":
    user = create_demo_user()
    if user:
        print("\n" + "="*50)
        print("DEMO CREDENTIALS:")
        print("="*50)
        print(f"Email: demo@recruitai.com")
        print(f"Password: demo123")
        print(f"PIN: 123456")
        print(f"User ID: {user.user_id}")
        print("\nYou can now login with these credentials.")
        print("="*50)