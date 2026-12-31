from database import get_supabase_client

try:
    client = get_supabase_client()
    print("✅ Supabase client initialized successfully!")
except Exception as exc:
    print("❌ Connection failed:", exc)