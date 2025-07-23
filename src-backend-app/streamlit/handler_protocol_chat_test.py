import streamlit as st
import requests
import json
from typing import Dict, Any
import traceback

# Configuration
API_BASE_URL = "http://localhost:8000"
DEFAULT_PROTOCOL_ID = "KP-1234B123"

# Available section types
SECTION_TYPES = [
    "objectives_endpoints",
    "study_design", 
    "eligibility_criteria",
    "study_intervention",
    "schedule_activities",
    "statistical_considerations"
]

def main():
    st.set_page_config(
        page_title="Chat Agent Tester",
        page_icon="🤖",
        layout="wide"
    )
    
    st.title("🤖 Protocol Chat Agent Tester (Local)")
    st.markdown("Test your protocol development chat agents locally")
    
    # Test API connection
    if st.sidebar.button("🔗 Test API Connection"):
        test_api_connection()
    
    # Sidebar for configuration
    with st.sidebar:
        st.header("Configuration")
        protocol_id = st.text_input("Protocol ID", value=DEFAULT_PROTOCOL_ID)
        section_type = st.selectbox("Section Type", SECTION_TYPES)
        
        st.markdown("---")
        
        # Start new conversation
        if st.button("🚀 Start New Conversation"):
            with st.spinner("Starting conversation..."):
                conversation_id = start_conversation(protocol_id, section_type)
                if conversation_id:
                    st.session_state.conversation_id = conversation_id
                    st.session_state.protocol_id = protocol_id
                    st.success(f"Started conversation: {conversation_id[:8]}...")
                    st.rerun()
        
        # Display current conversation
        if 'conversation_id' in st.session_state:
            st.info(f"**Current Conversation:** {st.session_state.conversation_id[:8]}...")
            st.info(f"**Protocol ID:** {st.session_state.get('protocol_id', 'Unknown')}")
            
            if st.button("📋 Load History"):
                st.session_state.refresh_history = True
                st.rerun()
            
            if st.button("🗑️ Clear Conversation"):
                if 'conversation_id' in st.session_state:
                    del st.session_state.conversation_id
                if 'protocol_id' in st.session_state:
                    del st.session_state.protocol_id
                if 'history' in st.session_state:
                    del st.session_state.history
                st.rerun()
    
    # Main chat interface
    if 'conversation_id' not in st.session_state:
        st.info("👈 Start a conversation from the sidebar to begin testing")
        show_test_endpoints()
        return
    
    # Display conversation history
    if st.button("🔄 Refresh") or st.session_state.get('refresh_history', False):
        st.session_state.refresh_history = False
        history = get_conversation_history(st.session_state.conversation_id)
        if history:
            st.session_state.history = history
    
    # Show conversation history
    if 'history' in st.session_state:
        history = st.session_state.history
        
        # Display gathered information
        if history.get('gathered_information'):
            with st.expander("📊 Gathered Information"):
                st.json(history['gathered_information'])
        
        # Display completeness info
        completeness_score = history.get('completeness_score', 0)
        ready_for_finalization = history.get('ready_for_finalization', False)
        
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Completeness Score", f"{completeness_score}%")
        with col2:
            st.metric("Ready for Finalization", "✅" if ready_for_finalization else "❌")
        
        # Display messages
        st.subheader("💬 Conversation History")
        
        for message in history.get('messages', []):
            role = message['role']
            content = message['content']
            timestamp = message.get('timestamp', '')
            
            if role == 'user':
                with st.chat_message("user"):
                    st.write(content)
                    if timestamp:
                        st.caption(f"Sent at: {timestamp}")
            else:
                with st.chat_message("assistant"):
                    st.write(content)
                    if timestamp:
                        st.caption(f"Responded at: {timestamp}")
    
    # Chat input
    st.markdown("---")
    user_message = st.text_area(
        "💭 Your message:",
        height=100,
        placeholder="Ask the agent about protocol development...",
        key="user_input"
    )
    
    col1, col2 = st.columns([1, 4])
    
    with col1:
        if st.button("📤 Send Message", type="primary"):
            if user_message.strip():
                with st.spinner("Agent is thinking..."):
                    response = send_message(
                        st.session_state.conversation_id,
                        st.session_state.get('protocol_id', DEFAULT_PROTOCOL_ID),
                        user_message
                    )
                    
                    if response:
                        st.success("Message sent!")
                        # Clear the text area and refresh
                        st.session_state.refresh_history = True
                        # Clear the input
                        st.session_state.user_input = ""
                        st.rerun()
                    else:
                        st.error("Failed to send message")
            else:
                st.warning("Please enter a message")

def test_api_connection():
    """Test if the API is reachable"""
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        if response.status_code == 200:
            st.sidebar.success("✅ API is reachable!")
            data = response.json()
            st.sidebar.json(data)
        else:
            st.sidebar.error(f"❌ API returned status: {response.status_code}")
    except Exception as e:
        st.sidebar.error(f"❌ Cannot reach API: {str(e)}")

def show_test_endpoints():
    """Show available test endpoints"""
    st.subheader("🔗 Available Test Endpoints")
    
    endpoints = [
        {"method": "POST", "url": "/protocol/local/start-conversation", "description": "Start a new conversation"},
        {"method": "POST", "url": "/protocol/local/send-message", "description": "Send a message"},
        {"method": "GET", "url": "/protocol/local/conversation/{id}/history", "description": "Get conversation history"},
        {"method": "GET", "url": "/protocol/local/conversations", "description": "Get all conversations"},
        {"method": "GET", "url": "/protocol/local/test-data", "description": "Get test data and examples"}
    ]
    
    for endpoint in endpoints:
        st.code(f"{endpoint['method']} {endpoint['url']}")
        st.caption(endpoint['description'])
        st.markdown("---")

def start_conversation(protocol_id: str, section_type: str) -> str:
    """Start a new conversation"""
    try:
        # Fixed URL to match the local route
        response = requests.post(
            f"{API_BASE_URL}/protocol/local/start-conversation",
            params={
                "protocol_id": protocol_id,
                "section_type": section_type,
                "title": f"Test {section_type.replace('_', ' ').title()}"
            },
            timeout=30
        )
        
        if response.status_code == 200:
            data = response.json()
            return data["conversation_id"]
        else:
            st.error(f"Failed to start conversation: {response.status_code}")
            st.error(f"Response: {response.text}")
            return None
            
    except Exception as e:
        st.error(f"Error starting conversation: {e}")
        st.error(f"Traceback: {traceback.format_exc()}")
        return None

def send_message(conversation_id: str, protocol_id: str, message: str) -> bool:
    """Send a message to the conversation"""
    try:
        # Fixed URL to match the local route
        response = requests.post(
            f"{API_BASE_URL}/protocol/local/send-message",
            params={
                "conversation_id": conversation_id,
                "protocol_id": protocol_id,
                "message": message,
                "model": "gpt-4"
            },
            timeout=60  # Longer timeout for agent responses
        )
        
        if response.status_code == 200:
            return True
        else:
            st.error(f"Failed to send message: {response.status_code}")
            st.error(f"Response: {response.text}")
            return False
        
    except Exception as e:
        st.error(f"Error sending message: {e}")
        st.error(f"Traceback: {traceback.format_exc()}")
        return False

def get_conversation_history(conversation_id: str) -> Dict[str, Any]:
    """Get conversation history"""
    try:
        # Fixed URL to match the local route
        response = requests.get(
            f"{API_BASE_URL}/protocol/local/conversation/{conversation_id}/history",
            timeout=30
        )
        
        if response.status_code == 200:
            return response.json()
        else:
            st.error(f"Failed to get history: {response.status_code}")
            st.error(f"Response: {response.text}")
            return None
            
    except Exception as e:
        st.error(f"Error getting history: {e}")
        st.error(f"Traceback: {traceback.format_exc()}")
        return None

if __name__ == "__main__":
    main()