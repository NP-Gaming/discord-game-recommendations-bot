import time
import aiohttp

class IGDBClient:
    def __init__(self, client_id: str, client_secret: str):
        self.client_id              = client_id
        self.client_secret          = client_secret
        self.token: str | None      = None
        self.token_expire: float    = None
    
    async def ensure_token(self, session):
        if self.token and time.time() < self.token_expire - 15:
            return
        async with session.post(
            "https://id.twitch.tv/oauth2/token", 
            params = {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials"
                }
            ) as response:
                response.raise_for_status()
                data = await response.json()
                self.token = data["access_token"]
                self.token_expire = time.time() + data["expires_in"]
    
    async def fetch(self, endpoint: str, query: str) -> dict:
        async with aiohttp.ClientSession() as session:
            await self.ensure_token(session)
            header = {
                "Client-ID": self.client_id,
                "Authorization": f"Bearer {self.token}",
                }
            async with session.post(
                f"https://api.igdb.com/v4/{endpoint}",
                headers = header,
                data = query
                ) as response:
                    response.raise_for_status()
                    return await response.json()
