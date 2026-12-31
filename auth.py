import streamlit as st
from database import get_supabase_client


def signup(email: str, password: str):
    try:
        supabase = get_supabase_client()
        response = supabase.auth.sign_up({"email": email, "password": password})
        if response.session and response.user:
            st.session_state["access_token"] = response.session.access_token
            st.session_state["refresh_token"] = response.session.refresh_token
            st.session_state["user"] = response.user
            supabase.postgrest.auth(response.session.access_token)
            return True, "Account created and signed in successfully."
        return True, "Account created. Check your email to confirm the address, then log in."
    except Exception as exc:
        return False, str(exc)


def login(email: str, password: str):
    try:
        supabase = get_supabase_client()
        response = supabase.auth.sign_in_with_password({"email": email, "password": password})
        session = response.session
        if not session or not response.user:
            return False, "Login did not return a valid session. Check your email confirmation."
        st.session_state["access_token"] = session.access_token
        st.session_state["refresh_token"] = session.refresh_token
        st.session_state["user"] = response.user
        supabase.postgrest.auth(session.access_token)
        return True, "Login successful!"
    except Exception as exc:
        return False, str(exc)


def logout():
    try:
        get_supabase_client().auth.sign_out()
    except Exception:
        pass
    for key in ("access_token", "refresh_token", "user"):
        st.session_state.pop(key, None)
