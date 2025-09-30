import tiktoken
from transformers import GPT2TokenizerFast
from typing import Optional, Dict, Any, List
from datetime import date
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.sqlalchemy_models.user.user import User, UserProfile, UserContact
from common.utils.config_settings import get_settings

# Get application settings
settings = get_settings()

# default tokenizer to get a approximation of token count
tokenizer = GPT2TokenizerFast.from_pretrained("gpt2")


def openai_count_tokens(text: str, model: str = "gpt-3.5-turbo") -> int:
    """Count tokens in text using tiktoken"""
    try:
        encoding = tiktoken.encoding_for_model(model)
        return len(encoding.encode(text))
    except:
        # Fallback estimation
        return len(text.split()) * 1.3


def estimate_appr_token_count(text: str) -> int:
    return len(tokenizer.encode(text))


async def _get_user_details(db: DBSession, user_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """
    Get user details for the given user IDs including profile and contact information
    """
    if not user_ids:
        return {}
    
    # Fetch all users, profiles, and contacts at once
    users_query = select(User).where(User.id.in_(user_ids))
    profiles_query = select(UserProfile).where(UserProfile.user_id.in_(user_ids))
    contacts_query = select(UserContact).where(UserContact.user_id.in_(user_ids))
    
    users_result = await db.execute(users_query)
    profiles_result = await db.execute(profiles_query)
    contacts_result = await db.execute(contacts_query)
    
    users = users_result.scalars().all()
    profiles = profiles_result.scalars().all()
    contacts = contacts_result.scalars().all()
    
    # Create mappings for quick lookup
    user_map = {user.id: user for user in users}
    profile_map = {profile.user_id: profile for profile in profiles}
    contact_map = {contact.user_id: contact for contact in contacts}
    
    # Build detailed user information dictionary
    user_details = {}
    for user_id in user_ids:
        user = user_map.get(user_id)
        profile = profile_map.get(user_id)
        contact = contact_map.get(user_id)
        
        if user:
            user_details[user_id] = {
                "name": user.name,
                "email": user.email,
                "profile_photo_original_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_original_url)
                    if user.profile_photo_original_url else None
                ),
                "profile_photo_thumbnail_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_thumbnail_url)
                    if user.profile_photo_thumbnail_url else None
                ),
                "profile_photo_medium_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_medium_url)
                    if user.profile_photo_medium_url else None
                ),
                "date_of_birth": profile.date_of_birth.isoformat() if profile and profile.date_of_birth else None,
                "company_name": profile.company_name if profile else None,
                "phone_primary": contact.phone_primary if contact else None,
                "address_line1": contact.address_line1 if contact else None,
                "address_line2": contact.address_line2 if contact else None,
                "city": contact.city if contact else None,
                "state": contact.state if contact else None,
                "postal_code": contact.postal_code if contact else None,
                "country": contact.country if contact else None
            }
        else:
            # Provide fallback for missing users
            user_details[user_id] = {
                "name": f"Unknown User ({user_id})",
                "email": None,
                "profile_photo_original_url": None,
                "profile_photo_thumbnail_url": None,
                "profile_photo_medium_url": None,
                "date_of_birth": None,
                "company_name": None,
                "phone_primary": None,
                "address_line1": None,
                "address_line2": None,
                "city": None,
                "state": None,
                "postal_code": None,
                "country": None
            }
    
    return user_details