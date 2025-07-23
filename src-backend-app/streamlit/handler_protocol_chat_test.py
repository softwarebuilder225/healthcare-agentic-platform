import streamlit as st
import requests
import json
from typing import Dict, Any
import traceback
import asyncio
import time

# Configuration
API_BASE_URL = "http://localhost:8000"
DEFAULT_PROTOCOL_ID = 3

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
    st.markdown("Test your protocol development chat agents locally with **streaming responses**")
    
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
    
    # Chat input with streaming support
    st.markdown("---")
    user_message = st.text_area(
        "💭 Your message:",
        height=100,
        placeholder="Ask the agent about protocol development...",
        key="user_input"
    )
    
    col1, col2, col3 = st.columns([1, 1, 3])
    
    with col1:
        if st.button("📤 Send Message", type="primary"):
            if user_message.strip():
                # Create a placeholder for the streaming response
                response_placeholder = st.empty()
                
                with st.spinner("Connecting to agent..."):
                    stream_response = send_message_streaming(
                        st.session_state.conversation_id,
                        st.session_state.get('protocol_id', DEFAULT_PROTOCOL_ID),
                        user_message
                    )
                    
                    if stream_response:
                        # Initialize variables for streaming display
                        current_response = ""
                        agent_started = False
                        
                        # Process the stream
                        for chunk_data in parse_sse_stream(stream_response):
                            chunk_type = chunk_data.get('type', '')
                            content = chunk_data.get('content', '')
                            
                            if chunk_type == 'user_message_saved':
                                # Show user message immediately
                                with response_placeholder.container():
                                    st.chat_message("user").write(user_message)
                                    
                            elif chunk_type == 'agent_thinking':
                                # Show thinking indicator
                                display_typing_indicator()
                                
                            elif chunk_type == 'agent_chunk':
                                if not agent_started:
                                    agent_started = True
                                    current_response = ""
                                
                                current_response += content
                                
                                # Update the display with accumulated response
                                with response_placeholder.container():
                                    st.chat_message("user").write(user_message)
                                    with st.chat_message("assistant"):
                                        st.write(current_response + "▌")  # Add cursor
                                        
                            elif chunk_type == 'agent_complete':
                                # Final response
                                with response_placeholder.container():
                                    st.chat_message("user").write(user_message)
                                    with st.chat_message("assistant"):
                                        st.write(content)
                                        st.caption(f"✅ Completed in {chunk_data.get('execution_time_ms', 0)}ms at {chunk_data.get('timestamp', '')}")
                                
                                # Refresh history and clear input
                                st.session_state.refresh_history = True
                                st.session_state.user_input = ""
                                break
                                
                            elif chunk_type == 'error':
                                st.error(f"Agent error: {content}")
                                break
                                
                            elif chunk_type == 'stream_end':
                                break
                        
                        # Force a rerun to refresh the interface
                        time.sleep(0.5)
                        st.rerun()
                    else:
                        st.error("Failed to establish streaming connection")
            else:
                st.warning("Please enter a message")
    
    with col2:
        # Add a toggle for streaming vs non-streaming
        use_streaming = st.checkbox("🌊 Use Streaming", value=True, help="Enable real-time streaming responses")
        
        if not use_streaming and st.button("📤 Send (Non-Streaming)"):
            if user_message.strip():
                with st.spinner("Agent is thinking..."):
                    response = send_message(
                        st.session_state.conversation_id,
                        st.session_state.get('protocol_id', DEFAULT_PROTOCOL_ID),
                        user_message
                    )
                    
                    if response:
                        st.success("Message sent!")
                        st.session_state.refresh_history = True
                        st.session_state.user_input = ""
                        st.rerun()
                    else:
                        st.error("Failed to send message")

# Add to your Streamlit app
def display_typing_indicator():
    """Display a typing indicator animation"""
    placeholder = st.empty()
    for i in range(3):
        placeholder.write("🤖 Typing" + "." * (i + 1))
        time.sleep(0.5)
    placeholder.empty()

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

def send_message_streaming(conversation_id: str, protocol_id: str, message: str, model: str = "gpt-4"):
    """Send a message and return streaming response"""
    try:
        # Use the new streaming endpoint
        response = requests.post(
            f"{API_BASE_URL}/protocol/local/send-message-stream",
            params={
                "conversation_id": conversation_id,
                "protocol_id": protocol_id,
                "message": message,
                "model": model
            },
            stream=True,  # Enable streaming
            timeout=120
        )
        
        if response.status_code == 200:
            return response
        else:
            st.error(f"Failed to send message: {response.status_code}")
            st.error(f"Response: {response.text}")
            return None
            
    except Exception as e:
        st.error(f"Error sending message: {e}")
        st.error(f"Traceback: {traceback.format_exc()}")
        return None

def send_message_with_retry(conversation_id, protocol_id, message, max_retries=3):
    """Send message with retry logic for streaming"""
    for attempt in range(max_retries):
        try:
            return send_message_streaming(conversation_id, protocol_id, message)
        except Exception as e:
            if attempt == max_retries - 1:
                raise e
            st.warning(f"Attempt {attempt + 1} failed, retrying...")
            time.sleep(1)

def parse_sse_stream(response):
    """Parse Server-Sent Events stream"""
    for line in response.iter_lines(decode_unicode=True):
        if line.startswith('data: '):
            try:
                data = json.loads(line[6:])  # Remove 'data: ' prefix
                yield data
            except json.JSONDecodeError:
                continue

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