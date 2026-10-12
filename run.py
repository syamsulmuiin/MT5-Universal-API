import os
from dotenv import load_dotenv
from generate_api_key import provision, ENV_FILE
import uvicorn
provision()
load_dotenv(dotenv_path=ENV_FILE, override=True)
uvicorn.run('main:app',host=os.getenv('HOST','127.0.0.1'),port=int(os.getenv('PORT','8000')),workers=1)
