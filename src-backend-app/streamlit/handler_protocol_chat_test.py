import streamlit as st
import requests
import json
from typing import Dict, Any, Optional
import traceback
import asyncio
import time
import websocket
import threading
import uuid

# Configuration
API_BASE_URL = "http://localhost:8000"
WS_BASE_URL = "ws://localhost:8000"
DEFAULT_PROTOCOL_ID = 1
DEFAULT_USER_ID = 1

# Initialize session state
if 'ws_messages' not in st.session_state:
    st.session_state.ws_messages = []
if 'ws_connected' not in st.session_state:
    st.session_state.ws_connected = False
if 'ws_client' not in st.session_state:
    st.session_state.ws_client = None
if 'current_response' not in st.session_state:
    st.session_state.current_response = ""
if 'streaming_complete' not in st.session_state:
    st.session_state.streaming_complete = True
if 'auth_token' not in st.session_state:
    st.session_state.auth_token = None
if 'auth_cookies' not in st.session_state:
    st.session_state.auth_cookies = None

def main():
    st.set_page_config(
        page_title="Protocol Chat Agent Tester",
        page_icon="🤖",
        layout="wide"
    )
    
    st.title("🤖 Protocol Chat Agent Tester - Unified Architecture")
    st.markdown("Test your protocol chat agents with **real-time WebSocket streaming** 🚀")
    st.caption("All sections (Content, KB, General Chat) use the same unified API")
    
    # Check authentication first
    if not st.session_state.auth_token:
        show_login_screen()
        return
    
    # Test API connection
    if st.sidebar.button("🔗 Test API Connection"):
        test_api_connection()
    
    # Sidebar for configuration
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # Show logged-in status
        st.success(f"✅ Authenticated")
        if st.button("🚪 Logout"):
            st.session_state.auth_token = None
            st.session_state.auth_cookies = None
            st.rerun()
        
        st.markdown("---")
        
        # Connection mode selection
        connection_mode = st.radio(
            "Connection Mode",
            ["🌐 WebSocket (Advanced Streaming)", "📡 SSE (Server-Sent Events)", "📨 REST API (No Streaming)"],
            help="Choose how to communicate with the agent"
        )
        
        protocol_id = st.number_input("Protocol ID", value=DEFAULT_PROTOCOL_ID, min_value=1)
        user_id = st.number_input("User ID", value=DEFAULT_USER_ID, min_value=1)
        
        st.markdown("---")
        st.subheader("🗨️ Conversation Management")
        
        # Start new conversation
        if st.button("🚀 Start New Conversation", use_container_width=True):
            with st.spinner("Creating conversation..."):
                section_id = st.session_state.get('selected_section_id')
                if not section_id:
                    st.error("Please select a section first!")
                else:
                    conversation_data = enter_section_chat(protocol_id, section_id, user_id)
                    if conversation_data:
                        st.session_state.conversation_id = conversation_data.get('conversation_id')
                        st.session_state.protocol_id = protocol_id
                        st.session_state.user_id = user_id
                        
                        # Load initial messages from the response
                        messages = []
                        for msg in conversation_data.get('messages', []):
                            messages.append({
                                'role': msg.get('role', 'user'),
                                'content': msg.get('content', ''),
                                'timestamp': msg.get('timestamp', ''),
                                'metadata': msg.get('metadata', {})
                            })
                        st.session_state.messages = messages
                        
                        st.success(f"✅ Conversation started: {st.session_state.conversation_id}")
                        st.success(f"📝 Loaded {len(messages)} initial messages")
                        st.rerun()
        
        # Section selection
        if st.button("📋 Select Section", use_container_width=True):
            st.session_state.show_section_selector = True
            st.rerun()
        
        # Show selected section info
        if 'selected_section_id' in st.session_state:
            st.info("**📍 Selected Section**")
            section_title = st.session_state.get('selected_section_title', 'Unknown')
            section_type = st.session_state.get('selected_section_type', 'unknown')
            emoji = get_section_emoji(section_type)
            st.write(f"{emoji} {section_title}")
            st.caption(f"Type: {section_type}")
        
        # Display current session info
        if 'conversation_id' in st.session_state:
            st.markdown("---")
            st.success("✅ **Active Conversation**")
            st.info(f"**ID:** `{st.session_state.conversation_id}`")
            st.info(f"**Protocol:** `{st.session_state.get('protocol_id', 'N/A')}`")
            st.info(f"**User:** `{st.session_state.get('user_id', 'N/A')}`")
            
            # WebSocket connection status
            if connection_mode.startswith("🌐"):
                if st.session_state.ws_connected:
                    st.success("🟢 WebSocket Connected")
                else:
                    st.warning("🔴 WebSocket Disconnected")
            
            col1, col2 = st.columns(2)
            with col1:
                if st.button("� Refresh", use_container_width=True):
                    load_conversation_history()
                    st.rerun()
            
            with col2:
                if st.button("🗑️ Clear", use_container_width=True):
                    disconnect_websocket()
                    clear_session()
                    st.rerun()
        
        st.markdown("---")
        st.subheader("🔧 Debug Options")
        show_raw_messages = st.checkbox("Show Raw WebSocket Messages", value=False)
        show_metadata = st.checkbox("Show Message Metadata", value=True)
        
    # Section selector modal
    if st.session_state.get('show_section_selector', False):
        show_section_selector(protocol_id)
    
    # Main chat interface
    if 'conversation_id' not in st.session_state:
        show_welcome_screen()
        return
    
    # Debug: Show message count
    msg_count = len(st.session_state.get('messages', []))
    st.info(f"💬 Displaying {msg_count} messages in conversation")
    
    # Display messages
    display_chat_messages(show_metadata)
    
    # WebSocket message debug view (show automatically if there are messages)
    if connection_mode.startswith("🌐") and st.session_state.ws_messages:
        with st.expander(f"🐛 WebSocket Debug ({len(st.session_state.ws_messages)} messages)", expanded=False):
            for msg in st.session_state.ws_messages[-20:]:
                st.json(msg)
    
    # Chat input
    st.markdown("---")
    
    # Message input area (using chat_input which auto-clears)
    if st.session_state.streaming_complete:
        user_message = st.chat_input(
            "💭 Ask about the protocol section...",
            key="message_input",
        )
        
        if user_message:
            handle_send_message(user_message, connection_mode)
    else:
        st.warning("⏳ Streaming in progress...")
        if st.button("⏹️ Stop Streaming"):
            disconnect_websocket()
            st.session_state.streaming_complete = True
            st.rerun()

# Helper Functions

def show_login_screen():
    """Show login screen for authentication"""
    st.info("🔐 **Authentication Required**")
    st.markdown("Please enter your credentials or provide an authentication token")
    
    tab1, tab2 = st.tabs(["🔑 Use Token", "📝 Login"])
    
    with tab1:
        st.markdown("### Enter Auth Token")
        st.markdown("If you have a `kitsa_access_token`, paste it here:")
        
        token = st.text_input("Auth Token", type="password", key="token_input")
        
        if st.button("Set Token", type="primary"):
            if token:
                st.session_state.auth_token = token
                st.session_state.auth_cookies = {"kitsa_access_token": token}
                st.success("✅ Token set! Reloading...")
                time.sleep(1)
                st.rerun()
            else:
                st.error("Please enter a token")
    
    with tab2:
        st.markdown("### Login with Credentials")
        st.info("🚧 Direct login not implemented yet. Please use the token tab with a valid `kitsa_access_token` from your browser cookies.")
        st.markdown("""
        **How to get your token:**
        1. Log in to the app in your browser
        2. Open Developer Tools (F12)
        3. Go to Application/Storage → Cookies
        4. Find `kitsa_access_token`
        5. Copy the value and paste it in the "Use Token" tab
        """)

def show_welcome_screen():
    """Show welcome screen when no conversation is active"""
    st.info("👈 **Get Started:** Select a section and start a conversation from the sidebar")
    
    st.markdown("### 🎯 Unified Architecture")
    st.success("""
    **All sections are treated identically!**
    - 📄 Content sections (Objectives, Design, etc.)
    - 📚 Knowledge Base section
    - 💬 General Chat section
    
    → Same API, same chat experience, zero special cases!
    """)
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown("### 🌐 WebSocket Mode")
        st.markdown("""
        - ✅ Real-time streaming
        - ✅ Shows thinking deltas
        - ✅ Shows tool calls
        - ✅ Best UX
        """)
    
    with col2:
        st.markdown("### 📡 SSE Mode")
        st.markdown("""
        - ✅ HTTP-based streaming
        - ✅ Shows chunks
        - ⚠️ No WebSocket needed
        - ⚠️ Limited features
        """)
    
    with col3:
        st.markdown("### 📨 REST Mode")
        st.markdown("""
        - ✅ Simple request/response
        - ❌ No streaming
        - ❌ No real-time updates
        - ✅ Easy testing
        """)
    
    with st.expander("📖 How to Use"):
        st.markdown("""
        1. **Select a section** from the sidebar (any type works!)
        2. **Start a new conversation**
        3. **Choose connection mode** (WebSocket recommended)
        4. **Send messages** and watch the streaming response!
        
        **All Section Types Supported:**
        - 📄 Protocol Content Sections
        - 📚 Knowledge Base (research and search)
        - 💬 General Chat (Q&A about trials)
        
        **WebSocket Features:**
        - `thinking_delta`: See agent's reasoning in real-time
        - `tool_call_start`: Know when agent is using tools
        - `tool_call`: See which specific tool is called
        - `output`: Final response chunks
        - `done`: Completion signal
        """)

def show_section_selector(protocol_id: int):
    """Show modal for selecting a section - Unified for all section types"""
    with st.container():
        st.subheader("📋 Select a Section")
        st.caption("All sections use the same unified chat API")
        
        # Get sections for protocol
        sections = get_protocol_sections(protocol_id)
        
        if sections and sections.get('data'):
            data = sections['data']
            
            # Extract content and virtual sections from response
            content_sections = data.get('content', [])
            virtual_sections = data.get('virtual', [])
            
            # Categorize virtual sections into special sections (KB, General Chat) and others
            special_sections = []
            for section in virtual_sections:
                section_type = section.get('section_type', '').lower()
                if section_type in ['knowledge_base', 'general_chat']:
                    special_sections.append(section)
            
            # Display special sections first (KB, General Chat)
            if special_sections:
                st.markdown("### 🌟 Special Sections")
                for section in special_sections:
                    display_section_row(section)
                st.markdown("---")
            
            # Display content sections
            if content_sections:
                st.markdown("### 📄 Protocol Sections")
                for section in content_sections:
                    display_section_row(section)
            
            if not content_sections and not special_sections:
                st.warning("No sections found for this protocol")
        else:
            st.warning("No sections found for this protocol")
        
        if st.button("❌ Close"):
            st.session_state.show_section_selector = False
            st.rerun()

def display_section_row(section: Dict[str, Any]):
    """Display a single section row in the selector"""
    col1, col2, col3, col4 = st.columns([3, 2, 1, 1])
    
    section_type = section.get('section_type', 'N/A')
    
    with col1:
        # Add emoji based on section type
        emoji = get_section_emoji(section_type)
        st.write(f"{emoji} **{section.get('title', 'Untitled')}**")
        st.caption(f"Type: {section_type}")
    
    with col2:
        status = section.get('status', 'draft')
        # Display status with color
        if status == 'active':
            st.success(f"✅ {status}")
        elif status == 'completed':
            st.info(f"✔️ {status}")
        else:
            st.warning(f"📝 {status}")
    
    with col3:
        # Show section number if available
        section_number = section.get('section_number', '')
        if section_number:
            st.caption(f"§ {section_number}")
    
    with col4:
        if st.button("Select", key=f"select_{section['id']}"):
            st.session_state.selected_section_id = section['id']
            st.session_state.selected_section_title = section.get('title', 'Untitled')
            st.session_state.selected_section_type = section_type
            st.session_state.show_section_selector = False
            st.success(f"✅ Selected: {section.get('title')}")
            st.rerun()
    
    st.markdown("---")

def get_section_emoji(section_type: str) -> str:
    """Get emoji for section type"""
    emoji_map = {
        'knowledge_base': '📚',
        'general_chat': '💬',
        'full_protocol_objectives_endpoints': '🎯',
        'full_protocol_study_design': '📐',
        'full_protocol_eligibility_criteria': '✅',
        'full_protocol_study_intervention': '💊',
        'full_protocol_schedule_activities': '📅',
        'full_protocol_statistical_considerations': '📊',
    }
    return emoji_map.get(section_type.lower(), '📄')

def display_chat_messages(show_metadata: bool):
    """Display chat messages with streaming support"""
    st.subheader("💬 Conversation")
    
    messages = st.session_state.get('messages', [])
    
    for idx, msg in enumerate(messages):
        role = msg.get('role', 'user')
        content = msg.get('content', '')
        timestamp = msg.get('timestamp', '')
        metadata = msg.get('metadata', {})
        
        if role == 'user':
            with st.chat_message("user"):
                st.markdown(content)
                if show_metadata and timestamp:
                    st.caption(f"🕒 {timestamp}")
        
        elif role == 'assistant' or role == 'agent':
            with st.chat_message("assistant"):
                st.markdown(content)
                
                if show_metadata:
                    if timestamp:
                        st.caption(f"🕒 {timestamp}")
                    
                    # Show follow-up questions
                    if metadata.get('follow_up_questions'):
                        with st.expander("💡 Follow-up Questions"):
                            for q in metadata['follow_up_questions']:
                                if st.button(q, key=f"followup_{idx}_{hash(q)}"):
                                    st.session_state.message_input = q
                                    st.rerun()
                    
                    # Show references
                    if metadata.get('references_list'):
                        with st.expander("📚 References"):
                            st.json(metadata['references_list'])
        
        elif role == 'system':
            with st.chat_message("assistant", avatar="⚙️"):
                st.info(content)

def handle_send_message(message: str, connection_mode: str):
    """Handle sending message based on selected mode"""
    conversation_id = st.session_state.conversation_id
    protocol_id = st.session_state.protocol_id
    
    # Add user message to chat
    st.session_state.messages.append({
        'role': 'user',
        'content': message,
        'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
    })
    
    if connection_mode.startswith("🌐"):
        # WebSocket mode - this is BLOCKING and will rerun internally
        send_message_websocket(conversation_id, protocol_id, message)
    elif connection_mode.startswith("📡"):
        # SSE mode
        send_message_sse(conversation_id, protocol_id, message)
    else:
        # REST mode
        send_message_rest(conversation_id, protocol_id, message)
    
    # NOTE: Don't call st.rerun() here! The send functions handle it themselves

def send_message_websocket(conversation_id: int, protocol_id: int, message: str):
    """Send message via WebSocket with real-time streaming"""
    st.session_state.streaming_complete = False
    st.session_state.current_response = ""
    
    # Create WebSocket connection
    ws_url = f"{WS_BASE_URL}/protocol/{protocol_id}/ws/tool"
    
    # Placeholders for streaming response
    response_container = st.container()
    status_placeholder = st.empty()
    
    # Track completion and data in thread-safe way (not using session_state in callbacks)
    thread_data = {
        "is_done": False,
        "current_response": "",
        "status": "Connecting...",
        "messages": [],
        "error": None,
        "metadata": {},  # Store metadata from done message
        "thinking_log": []  # Store thinking deltas for display
    }
    
    try:
        def on_message(ws, raw_message):
            """Handle incoming WebSocket messages"""
            try:
                # Parse message
                msg_data = json.loads(raw_message)
                msg_type = msg_data.get('type', '')
                
                # Store for debug (in our thread-safe dict, not session_state)
                thread_data["messages"].append({
                    'timestamp': time.strftime('%H:%M:%S'),
                    'type': msg_type,
                    'data': msg_data
                })
                
                if msg_type == 'status':
                    status = msg_data.get('message', '')
                    # Parse status if it's JSON string
                    try:
                        if isinstance(status, str) and status.startswith('{'):
                            status_obj = json.loads(status)
                            status_content = status_obj.get('content', status)
                        else:
                            status_content = status
                    except json.JSONDecodeError:
                        status_content = status
                    
                    thread_data["status"] = f"Status: {status_content}"
                    if status_content == 'complete' or status == 'complete':
                        thread_data["is_done"] = True
                
                elif msg_type == 'thinking_delta':
                    content = json.loads(msg_data.get('message', '{}')).get('content', '')
                    # Store thinking content for detailed view
                    thread_data["thinking_log"].append(content)
                    # Show thinking content in status (truncated for brevity)
                    truncated = content[:80] + "..." if len(content) > 80 else content
                    thread_data["status"] = f"💭 Agent is thinking: {truncated}"
                
                elif msg_type == 'tool_call_start':
                    content = json.loads(msg_data.get('message', '{}')).get('content', '')
                    thread_data["status"] = f"🔧 {content}"
                
                elif msg_type == 'tool_call':
                    tool_name = json.loads(msg_data.get('message', '{}')).get('content', '')
                    thread_data["status"] = f"🛠️ Using tool: {tool_name}"
                
                elif msg_type == 'output':
                    # This is the streaming content! Add it to response
                    try:
                        message_content = msg_data.get('message', '{}')
                        # Debug: print what we received
                        print(f"[DEBUG] Received output message: {message_content[:200]}")
                        
                        parsed_message = json.loads(message_content)
                        chunk = parsed_message.get('content', '')
                        
                        # Debug: print the extracted chunk
                        print(f"[DEBUG] Extracted chunk: {chunk[:100]}")
                        
                        thread_data["current_response"] += chunk
                        thread_data["status"] = f"✍️ Generating response... ({len(thread_data['current_response'])} chars)"
                    except Exception as e:
                        print(f"[ERROR] Failed to parse output message: {e}")
                        print(f"[ERROR] Raw message: {msg_data}")
                
                elif msg_type == 'done':
                    thread_data["is_done"] = True
                    # Extract metadata from done message if present
                    done_data = json.loads(msg_data.get('message', '{}'))
                    if 'metadata' in done_data:
                        thread_data["metadata"] = done_data['metadata']
                    # DON'T close here - let backend send final 'status: complete' message
                    # ws.close() will be called when we get status='complete'
                
                elif msg_type == 'error':
                    error_msg = msg_data.get('message', 'Unknown error')
                    thread_data["status"] = f"❌ Error: {error_msg}"
                    thread_data["is_done"] = True
                    ws.close()
            
            except Exception as e:
                thread_data["status"] = f"Error processing message: {e}"
                print(f"Error in on_message: {e}")
        
        def on_error(ws, error):
            thread_data["status"] = f"WebSocket error: {error}"
            thread_data["is_done"] = True
            st.session_state.ws_connected = False
        
        def on_close(ws, close_status_code, close_msg):
            st.session_state.ws_connected = False
            thread_data["is_done"] = True
        
        def on_open(ws):
            st.session_state.ws_connected = True
            thread_data["status"] = "Connected, sending message..."
            # Send message
            payload = {
                'conversation_id': conversation_id,
                'message': message
            }
            ws.send(json.dumps(payload))
        
        # Create WebSocket client
        ws = websocket.WebSocketApp(
            ws_url,
            on_message=on_message,
            on_error=on_error,
            on_close=on_close,
            on_open=on_open,
            cookie=f"kitsa_access_token={get_auth_token()}"
        )
        
        # Run in thread
        wst = threading.Thread(target=ws.run_forever)
        wst.daemon = True
        wst.start()
        
        st.session_state.ws_client = ws
        
        # Show a progress indicator
        progress_text = st.empty()
        response_placeholder = response_container.empty()
        thinking_placeholder = st.empty()  # For showing thinking log
        
        max_wait = 600  # 10 minutes timeout (for complex queries with multiple tool calls)
        waited = 0
        last_update = time.time()
        
        progress_text.info("⏳ Waiting for response...")
        
        while not thread_data["is_done"] and waited < max_wait:
            # Display current status with more context
            elapsed_min = int(waited / 60)
            elapsed_sec = int(waited % 60)
            time_str = f"{elapsed_min}m {elapsed_sec}s" if elapsed_min > 0 else f"{elapsed_sec}s"
            
            status_msg = f"{thread_data['status']} | Elapsed: {time_str}"
            progress_text.info(status_msg)
            
            # Show thinking log if available
            if thread_data["thinking_log"]:
                with thinking_placeholder.expander("💭 Agent's Reasoning Process", expanded=True):
                    st.markdown("**What the agent is considering:**")
                    for idx, thought in enumerate(thread_data["thinking_log"][-5:], 1):  # Show last 5 thoughts
                        st.markdown(f"{idx}. {thought}")
            
            # Display streaming response with live updates
            if thread_data["current_response"]:
                with response_placeholder.container():
                    with st.chat_message("assistant"):
                        # Show live cursor to indicate streaming
                        st.markdown(thread_data["current_response"] + " ▌")
            
            time.sleep(0.2)
            waited += 0.2
        
        # Gracefully close WebSocket connection
        try:
            if ws and st.session_state.ws_connected:
                # Give backend time to send final messages
                time.sleep(0.5)
                ws.close()
                time.sleep(0.2)  # Wait for close to complete
        except Exception as e:
            pass  # Ignore close errors
        
        # Clear placeholders
        progress_text.empty()
        response_placeholder.empty()
        thinking_placeholder.empty()  # Clear thinking log
        
        # Copy thread data to session state for debugging
        st.session_state.ws_messages.extend(thread_data["messages"])
        st.session_state.current_response = thread_data["current_response"]
        
        # Debug output
        print(f"[DEBUG] Final response length: {len(thread_data['current_response'])}")
        print(f"[DEBUG] Final response preview: {thread_data['current_response'][:200]}")
        
        if waited >= max_wait:
            st.error("⏱️ Response timeout! The agent took too long to respond.")
        
        if thread_data.get("error"):
            st.error(f"❌ Error: {thread_data['error']}")
        
        # Save final message
        if thread_data["current_response"]:
            print(f"[DEBUG] Saving message to session state...")
            st.session_state.messages.append({
                'role': 'assistant',
                'content': thread_data["current_response"],
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                'metadata': thread_data.get("metadata", {})  # Use metadata from done message
            })
            print(f"[DEBUG] Total messages in session: {len(st.session_state.messages)}")
            response_len = len(thread_data["current_response"])
            st.success(f"✅ Received response ({response_len} chars)")
        else:
            print(f"[WARNING] No response content to save!")
            st.warning("⚠️ No response content received")
        
        st.session_state.streaming_complete = True
        
        # Give user a moment to see the status
        time.sleep(0.5)
        st.rerun()
        
    except Exception as e:
        st.error(f"Failed to connect WebSocket: {e}")
        st.session_state.streaming_complete = True

def send_message_sse(conversation_id: int, protocol_id: int, message: str):
    """Send message via SSE streaming"""
    st.session_state.streaming_complete = False
    response_placeholder = st.empty()
    status_placeholder = st.empty()
    
    try:
        status_placeholder.info("🤖 Sending message...")
        
        response = requests.post(
            f"{API_BASE_URL}/protocol/chat/stream/{conversation_id}",
            json={
                'protocol_id': protocol_id,
                'conversation_id': conversation_id,
                'message': message
            },
            stream=True,
            timeout=120
        )
        
        if response.status_code == 200:
            current_response = ""
            
            for line in response.iter_lines(decode_unicode=True):
                if line.startswith('data: '):
                    try:
                        data = json.loads(line[6:])
                        chunk_type = data.get('type', '')
                        content = data.get('content', '')
                        
                        if chunk_type == 'agent_chunk' or chunk_type == 'output':
                            current_response += content
                            with response_placeholder.container():
                                with st.chat_message("assistant"):
                                    st.markdown(current_response + "▌")
                        
                        elif chunk_type == 'done' or chunk_type == 'stream_end':
                            break
                    
                    except json.JSONDecodeError:
                        continue
            
            # Save final message
            if current_response:
                st.session_state.messages.append({
                    'role': 'assistant',
                    'content': current_response,
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
                })
            
            status_placeholder.success("✅ Complete!")
        else:
            st.error(f"Failed: {response.status_code}")
    
    except Exception as e:
        st.error(f"Error: {e}")
    
    finally:
        st.session_state.streaming_complete = True
        time.sleep(1)
        st.rerun()

def send_message_rest(conversation_id: int, protocol_id: int, message: str):
    """Send message via REST API (no streaming)"""
    status_placeholder = st.empty()
    
    try:
        status_placeholder.info("🤖 Sending message...")
        
        response = requests.post(
            f"{API_BASE_URL}/protocol/chat/send/{conversation_id}",
            json={
                'protocol_id': protocol_id,
                'conversation_id': conversation_id,
                'message': message
            },
            timeout=120
        )
        
        if response.status_code == 200:
            data = response.json()
            
            # Extract response content
            if data.get('status') == 'success':
                response_data = data.get('data', {})
                agent_message = response_data.get('message', 'No response')
                
                st.session_state.messages.append({
                    'role': 'assistant',
                    'content': agent_message,
                    'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'metadata': response_data
                })
                
                status_placeholder.success("✅ Complete!")
            else:
                st.error(f"Error: {data.get('message', 'Unknown error')}")
        else:
            st.error(f"Failed: {response.status_code}")
    
    except Exception as e:
        st.error(f"Error: {e}")
        st.error(traceback.format_exc())
    
    finally:
        time.sleep(1)
        st.rerun()


# API Helper Functions

def test_api_connection():
    """Test if the API is reachable and auth is working"""
    st.sidebar.markdown("### 🔍 Connection Test")
    
    # Test 1: Basic connectivity
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        if response.status_code == 200:
            st.sidebar.success("✅ API is reachable!")
        else:
            st.sidebar.error(f"❌ API returned status: {response.status_code}")
    except Exception as e:
        st.sidebar.error(f"❌ Cannot reach API: {str(e)}")
        return
    
    # Test 2: Authentication
    auth_cookies = get_auth_cookies()
    token = auth_cookies.get('kitsa_access_token', '') if auth_cookies else ''
    
    if not token:
        st.sidebar.error("❌ No auth token found!")
        return
    
    st.sidebar.info(f"🔐 Token length: {len(token)} chars")
    
    # Test 3: Try getting sections for protocol 1
    try:
        url = f"{API_BASE_URL}/protocol/section/list"
        response = requests.get(
            url,
            params={"protocol_id": 1},
            cookies=auth_cookies,
            timeout=10
        )
        
        if response.status_code == 200:
            data = response.json()
            sections = data.get('data', {}).get('sections', [])
            st.sidebar.success(f"✅ Auth works! Found {len(sections)} sections")
        elif response.status_code == 401:
            st.sidebar.error("🔒 401 Unauthorized - Token is invalid!")
            st.sidebar.warning("Token from dev site may not work on localhost")
        elif response.status_code == 404:
            st.sidebar.error("🔍 404 - Endpoint not found or protocol doesn't exist")
        else:
            st.sidebar.error(f"❌ Status {response.status_code}: {response.text[:100]}")
    
    except Exception as e:
        st.sidebar.error(f"❌ Auth test failed: {str(e)}")

def get_auth_token() -> str:
    """Get authentication token from session"""
    return st.session_state.get('auth_token', '')

def get_auth_cookies() -> Dict[str, str]:
    """Get authentication cookies"""
    return st.session_state.get('auth_cookies', {})

def get_auth_headers(user_id: int = DEFAULT_USER_ID) -> Dict[str, str]:
    """Get authentication headers for API requests"""
    headers = {
        "Content-Type": "application/json",
    }
    return headers

def clear_session():
    """Clear all session state"""
    keys_to_keep = ['_is_running']
    keys_to_delete = [k for k in st.session_state.keys() if k not in keys_to_keep]
    for key in keys_to_delete:
        del st.session_state[key]
    
    # Reinitialize
    st.session_state.ws_messages = []
    st.session_state.ws_connected = False
    st.session_state.ws_client = None
    st.session_state.current_response = ""
    st.session_state.streaming_complete = True
    st.session_state.messages = []

def disconnect_websocket():
    """Disconnect WebSocket if connected"""
    if st.session_state.ws_client:
        try:
            st.session_state.ws_client.close()
        except:
            pass
        st.session_state.ws_client = None
    st.session_state.ws_connected = False

def enter_section_chat(protocol_id: int, section_id: int, user_id: int) -> Optional[Dict[str, Any]]:
    """Enter or create a conversation for a section"""
    try:
        url = f"{API_BASE_URL}/protocol/chat/enter/{protocol_id}/{section_id}"
        
        st.info(f"🚀 Starting conversation: {url}")
        
        response = requests.get(
            url,
            headers=get_auth_headers(user_id),
            cookies=get_auth_cookies(),
            timeout=30
        )
        
        st.info(f"📡 Response Status: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            conversation_data = data.get('data', {})
            
            # Debug: Show what we got
            st.success(f"✅ Got conversation: {conversation_data.get('conversation_id')}")
            st.info(f"📝 Messages in response: {len(conversation_data.get('messages', []))}")
            
            return conversation_data
        else:
            st.error(f"❌ Failed: {response.status_code}")
            st.error(f"📄 Response: {response.text}")
            return None
    
    except Exception as e:
        st.error(f"💥 Error: {e}")
        st.error(traceback.format_exc())
        return None

def get_protocol_sections(protocol_id: int) -> Optional[Dict[str, Any]]:
    """Get sections for a protocol"""
    try:
        url = f"{API_BASE_URL}/protocol/section/list"
        params = {"protocol_id": protocol_id}
        
        # Get auth info
        auth_cookies = get_auth_cookies()
        token = auth_cookies.get('kitsa_access_token', '') if auth_cookies else ''
        
        st.info(f"🔍 Fetching sections from: {url}")
        st.info(f"📋 Params: {params}")
        
        # Debug token info
        with st.expander("🔐 Authentication Debug", expanded=True):
            if token:
                st.code(f"""
Token Length: {len(token)} characters
Token Preview: {token[:30]}...{token[-20:] if len(token) > 50 else ''}
Cookie Name: kitsa_access_token
                """)
            else:
                st.error("❌ NO AUTH TOKEN FOUND!")
        
        response = requests.get(
            url,
            params=params,
            headers=get_auth_headers(),
            cookies=auth_cookies,
            timeout=30
        )
        
        st.info(f"📡 Response Status: {response.status_code}")
        
        if response.status_code == 200:
            return response.json()
        elif response.status_code == 401:
            st.error("🔒 **401 Unauthorized**")
            st.error("Your token is invalid or expired!")
            st.info("""
            **Troubleshooting:**
            1. Token might be from dev site (different secret key)
            2. Token might have expired
            3. Try logging in again with a fresh token
            """)
            return None
        elif response.status_code == 404:
            st.error("🔍 **404 Not Found**")
            st.error(f"The endpoint doesn't exist or protocol_id={protocol_id} is invalid")
            st.error(f"🔗 Full URL: {response.url}")
            return None
        else:
            st.error(f"❌ Failed to get sections: {response.status_code}")
            st.error(f"🔗 Full URL: {response.url}")
            st.error(f"📄 Response: {response.text}")
            return None
    
    except Exception as e:
        st.error(f"💥 Error getting sections: {e}")
        st.error(traceback.format_exc())
        return None

def load_conversation_history():
    """Load conversation history from API"""
    if 'conversation_id' not in st.session_state:
        return
    
    try:
        response = requests.get(
            f"{API_BASE_URL}/protocol/chat/detail/{st.session_state.protocol_id}/{st.session_state.conversation_id}",
            params={"limit": 50},
            headers=get_auth_headers(st.session_state.get('user_id', DEFAULT_USER_ID)),
            cookies=get_auth_cookies(),
            timeout=30
        )
        
        if response.status_code == 200:
            data = response.json()
            conversation_data = data.get('data', {})
            
            # Convert messages to display format
            messages = []
            for msg in conversation_data.get('messages', []):
                messages.append({
                    'role': msg.get('role', 'user'),
                    'content': msg.get('content', ''),
                    'timestamp': msg.get('timestamp', ''),
                    'metadata': msg.get('metadata', {})
                })
            
            st.session_state.messages = messages
        else:
            st.error(f"Failed to load history: {response.status_code}")
            st.error(f"Response: {response.text}")
    
    except Exception as e:
        st.error(f"Error loading history: {e}")
        st.error(traceback.format_exc())

def parse_sse_stream(response):
    """Parse Server-Sent Events stream"""
    for line in response.iter_lines(decode_unicode=True):
        if line.startswith('data: '):
            try:
                data = json.loads(line[6:])  # Remove 'data: ' prefix
                yield data
            except json.JSONDecodeError:
                continue

if __name__ == "__main__":
    main()