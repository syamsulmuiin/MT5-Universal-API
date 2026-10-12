import os
from dotenv import load_dotenv
import uvicorn
load_dotenv()
uvicorn.run('main:app',host=os.getenv('HOST','127.0.0.1'),port=int(os.getenv('PORT','8000')),workers=1)
