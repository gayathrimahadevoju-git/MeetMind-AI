
import os
import streamlit as st
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()


def get_supabase_client() -> Client:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")

    if not url or not key:
        raise RuntimeError(
            "Supabase configuration missing. "
            "Check SUPABASE_URL and SUPABASE_KEY in .env"
        )

    # Create a session-specific client. Do not share user tokens
    # through a globally cached Supabase client.
    client = create_client(url, key)

    access_token = st.session_state.get("access_token")
    if access_token:
        client.postgrest.auth(access_token)

    return client
