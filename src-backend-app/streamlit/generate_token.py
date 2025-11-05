#!/usr/bin/env python3
"""
Generate a local JWT token for testing

Usage:
    python generate_token.py
"""
import sys
import os
import asyncio

# Add parent directory to path so we can import common modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common.auth.jwt_utils import create_token_pair

async def main():
    """Generate a JWT token for local testing"""
    print("\n🔐 Generating Local JWT Token...\n")
    
    # You can modify these values as needed
    user_data = {
        "sub": "1",  # User ID as string (required by JWT spec)
        "user_id": 1,
        "active_org_id": 1,
        "email": "test@example.com"
    }
    
    print(f"User Data: {user_data}\n")
    
    try:
        # create_token_pair returns: (access_token, refresh_token, access_expires, refresh_expires)
        access_token, refresh_token, access_expires, refresh_expires = await create_token_pair(
            data=user_data,
            db=None  # No DB session - just generating tokens
        )
        
        print("✅ Tokens Generated Successfully!\n")
        print("=" * 80)
        print("ACCESS TOKEN (use this for the Streamlit app):")
        print(access_token)
        print("=" * 80)
        print(f"\nExpires: {access_expires}")
        print("\n📋 Copy the ACCESS TOKEN above and paste it into the Streamlit app login screen.\n")
        
        return access_token
        
    except Exception as e:
        print(f"❌ Error generating token: {e}")
        import traceback
        traceback.print_exc()
        return None

if __name__ == "__main__":
    asyncio.run(main())
