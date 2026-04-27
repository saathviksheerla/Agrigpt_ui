"""
AgriGPT Assistant — Streamlit frontend
======================================
A chat interface that forwards user messages to a FastAPI backend
and displays the responses with optional source citations.

Conventions used:
- snake_case for variables/functions (PEP 8)
- UPPER_CASE for module-level constants
- All CSS lives in one `inject_styles()` function — keeps HTML/CSS
  out of business logic and makes it easy to find and edit.
- Session-state keys are defined once in `init_session_state()` so
  you can see at a glance what the app remembers across reruns.
"""

import uuid

import requests
import streamlit as st

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Background image served from LinkedIn CDN.
# Tip: store the URL in st.secrets if you want to swap it without code changes.
BG_IMAGE_URL = (
    "https://media.licdn.com/dms/image/v2/D5622AQEaHoF55JtIYA/"
    "feedshare-shrink_800/B56Z2bKA0tHgAc-/0/1776424586819"
    "?e=2147483647&v=beta&t=gSLdcNW8RB1dSISyVx18RYsgfI3gzv56aUJw3tjmx8E"
)

# ---------------------------------------------------------------------------
# Page configuration  (must be the very first Streamlit call)
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="AgriGPT Assistant",
    page_icon="🌾",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------

def inject_styles() -> None:
    """
    Inject all custom CSS into the page.

    Why a function?
    - Keeps styling in one place, separated from logic.
    - Easy to expand: add new selectors here without hunting through the file.

    Background layout:
    - `background-position: left center` pins the image to the LEFT side
      so the subject (the farmer / field) stays in frame.
    - `background-attachment: fixed` creates a parallax-like feel when
      the chat scrolls — the image stays put.
    - Semi-transparent overlays (`rgba(255,255,255,0.92)`) on chat bubbles
      keep text readable against a busy background.
    """
    st.markdown(
        f"""
        <style>
        /* ── Global background ───────────────────────────────────────── */
        .stApp {{
            background-image: url('{BG_IMAGE_URL}');
            background-size: cover;
            background-repeat: no-repeat;
            background-position: left center;   /* image anchored to the LEFT */
            background-attachment: fixed;
        }}

        /* ── Translucent frosted header ──────────────────────────────── */
        .stApp > header {{
            background-color: rgba(255, 255, 255, 0.85);
            backdrop-filter: blur(6px);
            -webkit-backdrop-filter: blur(6px);
        }}

        /* ── Chat bubbles & input box ────────────────────────────────── */
        /* Give every chat message and the input a readable white card. */
        .stChatMessage {{
            background-color: rgba(255, 255, 255, 0.92) !important;
            border-radius: 12px;
            padding: 8px 12px;
            margin-bottom: 6px;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
        }}

        /* The chat input sits at the bottom; match the card style. */
        .stChatInput {{
            background-color: rgba(255, 255, 255, 0.92) !important;
            border-radius: 12px;
        }}

        /* ── Sidebar ─────────────────────────────────────────────────── */
        /* Slightly opaque so the background shows through subtly. */
        [data-testid="stSidebar"] {{
            background-color: rgba(255, 255, 255, 0.88);
            backdrop-filter: blur(8px);
            -webkit-backdrop-filter: blur(8px);
        }}

        /* ── Sources badge ───────────────────────────────────────────── */
        /* Small pill-style label for citations shown under bot replies. */
        .agri-sources {{
            font-size: 0.78rem;
            color: #4a7c3f;          /* earthy green — on-brand for agri */
            margin-top: 4px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------

def init_session_state() -> None:
    """
    Declare every session-state key the app uses, with its default value.

    Streamlit reruns the entire script on every interaction, so
    `st.session_state` is the only way to keep values across reruns.
    We guard each key with `if key not in st.session_state` so we
    don't accidentally reset state on subsequent reruns.
    """
    defaults = {
        # The user's API key (entered in the sidebar).
        "api_key": "",
        # Unique identifier for this conversation.
        # A new ID is generated once per browser session.
        "chat_id": str(uuid.uuid4()),
        # List of message dicts: {"role": "user"|"assistant", "content": str, "sources": list}
        "messages": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def render_sidebar() -> None:
    """
    Render the settings panel in the sidebar.

    The sidebar holds things that are persistent / configurational,
    not part of the main conversation flow.
    """
    with st.sidebar:
        st.header("⚙️ Settings")

        # Password input so the key isn't visible in plain text.
        api_key_input = st.text_input(
            "API Key",
            type="password",
            value=st.session_state.api_key,
            help="Enter your backend API key if required.",
        )

        if st.button("Save API Key", use_container_width=True):
            st.session_state.api_key = api_key_input
            st.success("API key saved for this session.")

        st.divider()

        # Show the chat ID so the user can reference or share it.
        st.caption(f"**Session ID:** `{st.session_state.chat_id}`")

        # Let the user start a fresh conversation without refreshing the tab.
        if st.button("🔄 New conversation", use_container_width=True):
            st.session_state.chat_id = str(uuid.uuid4())
            st.session_state.messages = []
            st.rerun()


# ---------------------------------------------------------------------------
# Chat history renderer
# ---------------------------------------------------------------------------

def render_chat_history() -> None:
    """
    Loop through the saved messages and render each one as a chat bubble.

    We store messages ourselves in session_state so they survive reruns.
    Streamlit's `st.chat_message` handles the avatar and alignment
    automatically based on the role string ("user" or "assistant").
    """
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

            # Show source citations if the backend returned any.
            sources = msg.get("sources", [])
            if sources:
                sources_text = ", ".join(sources)
                st.markdown(
                    f'<p class="agri-sources">📚 Sources: {sources_text}</p>',
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# Backend communication
# ---------------------------------------------------------------------------

def call_backend(prompt: str) -> dict:
    """
    Send the user's message to the FastAPI backend and return the response.

    Parameters
    ----------
    prompt : str
        The user's message text.

    Returns
    -------
    dict
        Parsed JSON from the backend, expected shape:
        {"response": str, "sources": list[str]}

    Raises
    ------
    requests.exceptions.RequestException
        Re-raised so the caller can handle it gracefully in the UI.
    """
    # Read the backend URL from Streamlit secrets (defined in .streamlit/secrets.toml).
    # Using secrets keeps sensitive URLs out of source code.
    backend_url = st.secrets["BACKEND_URL"] + "/chat"

    payload = {
        "chatId": st.session_state.chat_id,
        "phone_number": "streamlit_user",   # placeholder identifier
        "message": prompt,
        "api_key": st.session_state.api_key,  # include API key if the backend requires it
    }

    # `raise_for_status()` turns HTTP 4xx/5xx into Python exceptions,
    # which we catch in the caller.
    response = requests.post(backend_url, json=payload, timeout=30)
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Main chat input handler
# ---------------------------------------------------------------------------

def handle_user_input() -> None:
    """
    Render the chat input box and process a new message if the user sends one.

    Flow:
    1. Display the input box (always visible at the bottom).
    2. If the user submits a message:
       a. Append it to session_state.messages and show it immediately.
       b. Call the backend with a spinner so the user knows work is happening.
       c. Append the assistant reply (or an error) and display it.
       d. Call st.rerun() to re-render the full history cleanly.
    """
    prompt = st.chat_input("Ask anything about agriculture…")

    if not prompt:
        # No input yet — nothing to do.
        return

    # 1. Save and display the user message immediately.
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # 2. Call the backend, show a spinner while waiting.
    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            try:
                data = call_backend(prompt)

                # Extract fields from the backend response.
                bot_content = data.get("response", "*(no response)*")
                sources = data.get("sources", [])

                # Display the reply.
                st.markdown(bot_content)
                if sources:
                    st.markdown(
                        f'<p class="agri-sources">📚 Sources: {", ".join(sources)}</p>',
                        unsafe_allow_html=True,
                    )

                # 3. Persist the reply in session state.
                st.session_state.messages.append(
                    {"role": "assistant", "content": bot_content, "sources": sources}
                )

            except requests.exceptions.RequestException as exc:
                # Surface the error gracefully — never crash silently.
                error_text = f"⚠️ Could not reach the backend: {exc}"
                st.error(error_text)
                st.session_state.messages.append(
                    {"role": "assistant", "content": error_text, "sources": []}
                )

    # 4. Rerun so the full history renders in order from the top.
    st.rerun()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """
    Orchestrate all rendering functions.

    Keeping `main()` as a thin coordinator makes the call-order obvious
    and each function independently testable.
    """
    inject_styles()
    init_session_state()
    render_sidebar()

    # Page header — brief, agricultural, friendly.
    st.title("🌾 AgriGPT Assistant")
    st.caption(
        "Ask me anything about crops, pests, diseases, soil health, "
        "and farming practices."
    )

    st.divider()

    render_chat_history()
    handle_user_input()


if __name__ == "__main__":
    main()