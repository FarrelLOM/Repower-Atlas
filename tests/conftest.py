import os
from cryptography.fernet import Fernet
for k, v in dict(DB_HOST="127.0.0.1", DB_NAME="t", DB_USER="t", DB_PASSWORD="t", JWT_SECRET="a" * 40, FERNET_KEY=Fernet.generate_key().decode(),
                 ADMIN_USER="a", ADMIN_PASSWORD="p", CLOUDINARY_CLOUD_NAME="c", CLOUDINARY_API_KEY="k", CLOUDINARY_API_SECRET="s").items():
    os.environ.setdefault(k, v)
