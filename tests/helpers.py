from fastapi.testclient import TestClient


def register_and_login(client: TestClient, email: str = "alice@example.com") -> str:
    password = "correct horse battery staple"
    client.post("/auth/register", json={"email": email, "password": password})
    token_response = client.post("/auth/token", data={"username": email, "password": password})
    return token_response.json()["access_token"]
