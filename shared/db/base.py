import os

from azure.identity import ManagedIdentityCredential
from django.db.backends.postgresql.base import DatabaseWrapper as PostgreSQLWrapper

credential = ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID"))


class DatabaseWrapper(PostgreSQLWrapper):
    def get_connection_params(self):
        params = super().get_connection_params()
        # Ask on every new connection; Azure Identity caches and refreshes the token.
        params["password"] = credential.get_token(
            "https://ossrdbms-aad.database.windows.net/.default"
        ).token
        return params
