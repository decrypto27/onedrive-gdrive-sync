#!/usr/bin/env python3
"""
OneDrive to Google Drive Sync Script

This script:
1. Authenticates with OneDrive and Google Drive
2. Lists all files in OneDrive
3. Lists all files in Google Drive
4. Identifies files missing in each location
5. Uploads missing files from OneDrive to Google Drive

Authentication is performed at runtime using OAuth flows.
"""

import os
import sys
import pickle
import hashlib
from pathlib import Path
from typing import List, Dict, Set, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

import msal
import requests
import io


SCOPES_GOOGLE = ['https://www.googleapis.com/auth/drive']
SCOPES_ONEDRIVE = ['Files.Read', 'Files.Read.All']

TEMP_DIR = Path(__file__).parent / 'temp'
GOOGLE_TOKEN_FILE = TEMP_DIR / 'google_drive_token.pickle'
GOOGLE_CREDS_FILE = TEMP_DIR / 'google_credentials.json'
ONEDRIVE_TOKEN_CACHE = TEMP_DIR / 'onedrive_token_cache.bin'


class OneDriveClient:
    """OneDrive API client using MSAL for authentication"""

    def __init__(self, client_id: str, tenant_id: str = 'common'):
        self.client_id = client_id
        self.tenant_id = tenant_id
        self.authority = f"https://login.microsoftonline.com/{tenant_id}"
        self.graph_endpoint = "https://graph.microsoft.com/v1.0"
        self.token_cache = msal.SerializableTokenCache()

        if ONEDRIVE_TOKEN_CACHE.exists():
            self.token_cache.deserialize(ONEDRIVE_TOKEN_CACHE.read_text())

        self.app = msal.PublicClientApplication(
            client_id=self.client_id,
            authority=self.authority,
            token_cache=self.token_cache
        )
        self.access_token = None

    def authenticate(self):
        """Authenticate with OneDrive using device code flow"""
        accounts = self.app.get_accounts()
        result = None

        if accounts:
            result = self.app.acquire_token_silent(SCOPES_ONEDRIVE, account=accounts[0])

        if not result:
            flow = self.app.initiate_device_flow(scopes=SCOPES_ONEDRIVE)

            if "user_code" not in flow:
                raise ValueError(f"Failed to create device flow: {flow.get('error_description')}")

            print("\n" + "="*60)
            print("ONEDRIVE AUTHENTICATION")
            print("="*60)
            print(f"\n{flow['message']}\n")

            result = self.app.acquire_token_by_device_flow(flow)

        if "access_token" in result:
            self.access_token = result['access_token']

            if self.token_cache.has_state_changed:
                ONEDRIVE_TOKEN_CACHE.write_text(self.token_cache.serialize())

            print("OneDrive authentication successful")
        else:
            raise Exception(f"OneDrive authentication failed: {result.get('error_description')}")

    def _make_request(self, endpoint: str, method: str = 'GET', **kwargs):
        """Make authenticated request to Microsoft Graph API"""
        headers = {
            'Authorization': f'Bearer {self.access_token}',
            'Content-Type': 'application/json'
        }

        url = f"{self.graph_endpoint}{endpoint}"
        response = requests.request(method, url, headers=headers, **kwargs)
        response.raise_for_status()
        return response.json()

    def list_files(self, folder_path: str = '/') -> List[Dict]:
        """List all files in OneDrive recursively"""
        all_files = []

        def _list_folder(path: str):
            if path == '/':
                endpoint = '/me/drive/root/children'
            else:
                endpoint = f'/me/drive/root:{path}:/children'

            try:
                data = self._make_request(endpoint)

                for item in data.get('value', []):
                    if 'file' in item:
                        all_files.append({
                            'id': item['id'],
                            'name': item['name'],
                            'path': f"{path}/{item['name']}" if path != '/' else f"/{item['name']}",
                            'size': item['size'],
                            'download_url': item.get('@microsoft.graph.downloadUrl'),
                            'hash': item.get('file', {}).get('hashes', {}).get('sha1Hash', '')
                        })
                    elif 'folder' in item:
                        folder_path = f"{path}/{item['name']}" if path != '/' else f"/{item['name']}"
                        _list_folder(folder_path)
            except requests.exceptions.HTTPError as e:
                print(f"Error listing folder {path}: {e}")

        _list_folder(folder_path)
        return all_files

    def download_file(self, file_info: Dict, local_path: Path):
        """Download a file from OneDrive"""
        if not file_info.get('download_url'):
            raise ValueError("File does not have a download URL")

        response = requests.get(file_info['download_url'], stream=True)
        response.raise_for_status()

        local_path.parent.mkdir(parents=True, exist_ok=True)

        with open(local_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)


class GoogleDriveClient:
    """Google Drive API client"""

    def __init__(self):
        self.service = None

    def authenticate(self):
        """Authenticate with Google Drive using OAuth2"""
        creds = None

        if GOOGLE_TOKEN_FILE.exists():
            with open(GOOGLE_TOKEN_FILE, 'rb') as token:
                creds = pickle.load(token)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                print("Refreshing Google Drive token...")
                creds.refresh(Request())
            else:
                if not GOOGLE_CREDS_FILE.exists():
                    print("\n" + "="*60)
                    print("ERROR: Google credentials file not found")
                    print("="*60)
                    print(f"\nPlease download OAuth2 credentials from Google Cloud Console")
                    print("and save them to: {GOOGLE_CREDS_FILE}")
                    print("\nSteps:")
                    print("1. Go to https://console.cloud.google.com/")
                    print("2. Create/select a project")
                    print("3. Enable Google Drive API")
                    print("4. Create OAuth2 credentials (Desktop app)")
                    print("5. Download JSON and save to the path above")
                    sys.exit(1)

                print("\n" + "="*60)
                print("GOOGLE DRIVE AUTHENTICATION")
                print("="*60)
                print("\nA browser window will open for authentication...\n")

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(GOOGLE_CREDS_FILE), SCOPES_GOOGLE
                )
                creds = flow.run_local_server(port=0)

            with open(GOOGLE_TOKEN_FILE, 'wb') as token:
                pickle.dump(creds, token)

            print("Google Drive authentication successful")

        self.service = build('drive', 'v3', credentials=creds)

    def list_files(self, folder_id: str = 'root') -> List[Dict]:
        """List all files in Google Drive recursively"""
        all_files = []

        def _list_folder(parent_id: str, path: str = '/'):
            page_token = None

            while True:
                query = f"'{parent_id}' in parents and trashed=false"

                results = self.service.files().list(
                    q=query,
                    pageSize=1000,
                    fields="nextPageToken, files(id, name, mimeType, size, md5Checksum)",
                    pageToken=page_token
                ).execute()

                items = results.get('files', [])

                for item in items:
                    if item['mimeType'] == 'application/vnd.google-apps.folder':
                        folder_path = f"{path}{item['name']}/" if path != '/' else f"/{item['name']}/"
                        _list_folder(item['id'], folder_path)
                    else:
                        file_path = f"{path}{item['name']}" if path != '/' else f"/{item['name']}"
                        all_files.append({
                            'id': item['id'],
                            'name': item['name'],
                            'path': file_path,
                            'size': int(item.get('size', 0)),
                            'hash': item.get('md5Checksum', '')
                        })

                page_token = results.get('nextPageToken')
                if not page_token:
                    break

        _list_folder(folder_id)
        return all_files

    def upload_file(self, local_path: Path, name: str, parent_id: str = 'root'):
        """Upload a file to Google Drive"""
        file_metadata = {
            'name': name,
            'parents': [parent_id]
        }

        media = MediaFileUpload(str(local_path), resumable=True)

        file = self.service.files().create(
            body=file_metadata,
            media_body=media,
            fields='id'
        ).execute()

        return file.get('id')

    def create_folder(self, name: str, parent_id: str = 'root') -> str:
        """Create a folder in Google Drive"""
        file_metadata = {
            'name': name,
            'mimeType': 'application/vnd.google-apps.folder',
            'parents': [parent_id]
        }

        file = self.service.files().create(
            body=file_metadata,
            fields='id'
        ).execute()

        return file.get('id')

    def find_or_create_folder(self, path: str, parent_id: str = 'root') -> str:
        """Find or create a folder path in Google Drive"""
        parts = [p for p in path.split('/') if p]

        current_parent = parent_id
        for part in parts:
            query = f"name='{part}' and mimeType='application/vnd.google-apps.folder' and '{current_parent}' in parents and trashed=false"

            results = self.service.files().list(
                q=query,
                fields='files(id, name)',
                pageSize=1
            ).execute()

            items = results.get('files', [])

            if items:
                current_parent = items[0]['id']
            else:
                current_parent = self.create_folder(part, current_parent)

        return current_parent


def calculate_file_hash(file_path: Path) -> str:
    """Calculate MD5 hash of a file"""
    md5_hash = hashlib.md5()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(4096), b""):
            md5_hash.update(chunk)
    return md5_hash.hexdigest()


def main():
    """Main sync function"""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    print("\n" + "="*60)
    print("OneDrive to Google Drive Sync Tool")
    print("="*60)

    print("\nEnter your OneDrive App Client ID:")
    print("(Get it from https://portal.azure.com/ -> App registrations)")
    onedrive_client_id = input("Client ID: ").strip()

    if not onedrive_client_id:
        print("Error: Client ID is required")
        sys.exit(1)

    onedrive = OneDriveClient(client_id=onedrive_client_id)
    gdrive = GoogleDriveClient()

    print("\n" + "="*60)
    print("Step 1: Authenticating with OneDrive")
    print("="*60)
    onedrive.authenticate()

    print("\n" + "="*60)
    print("Step 2: Authenticating with Google Drive")
    print("="*60)
    gdrive.authenticate()

    print("\n" + "="*60)
    print("Step 3: Listing files in OneDrive")
    print("="*60)
    onedrive_files = onedrive.list_files()
    print(f"Found {len(onedrive_files)} files in OneDrive")

    print("\n" + "="*60)
    print("Step 4: Listing files in Google Drive")
    print("="*60)
    gdrive_files = gdrive.list_files()
    print(f"Found {len(gdrive_files)} files in Google Drive")

    print("\n" + "="*60)
    print("Step 5: Comparing files")
    print("="*60)

    onedrive_set = {f['path'] for f in onedrive_files}
    gdrive_set = {f['path'] for f in gdrive_files}

    missing_in_gdrive = onedrive_set - gdrive_set
    missing_in_onedrive = gdrive_set - onedrive_set

    print(f"\nFiles in OneDrive but NOT in Google Drive: {len(missing_in_gdrive)}")
    if missing_in_gdrive:
        for path in sorted(missing_in_gdrive)[:10]:
            print(f"  - {path}")
        if len(missing_in_gdrive) > 10:
            print(f"  ... and {len(missing_in_gdrive) - 10} more")

    print(f"\nFiles in Google Drive but NOT in OneDrive: {len(missing_in_onedrive)}")
    if missing_in_onedrive:
        for path in sorted(missing_in_onedrive)[:10]:
            print(f"  - {path}")
        if len(missing_in_onedrive) > 10:
            print(f"  ... and {len(missing_in_onedrive) - 10} more")

    if not missing_in_gdrive:
        print("\nAll OneDrive files are already in Google Drive!")
        return

    print("\n" + "="*60)
    print("Step 6: Upload missing files to Google Drive")
    print("="*60)

    proceed = input(f"\nUpload {len(missing_in_gdrive)} files to Google Drive? (yes/no): ").strip().lower()

    if proceed != 'yes':
        print("Upload cancelled")
        return

    download_dir = TEMP_DIR / 'onedrive_downloads'
    download_dir.mkdir(exist_ok=True)

    onedrive_files_dict = {f['path']: f for f in onedrive_files}

    uploaded_count = 0
    failed_count = 0

    for file_path in sorted(missing_in_gdrive):
        file_info = onedrive_files_dict[file_path]

        try:
            print(f"\nProcessing: {file_path}")

            local_file = download_dir / file_info['name']
            print(f"  Downloading from OneDrive...")
            onedrive.download_file(file_info, local_file)

            folder_path = str(Path(file_path).parent)
            if folder_path == '.':
                parent_id = 'root'
            else:
                print(f"  Creating/finding folder structure...")
                parent_id = gdrive.find_or_create_folder(folder_path)

            print(f"  Uploading to Google Drive...")
            gdrive.upload_file(local_file, file_info['name'], parent_id)

            local_file.unlink()

            uploaded_count += 1
            print(f"  Success ({uploaded_count}/{len(missing_in_gdrive)})")

        except Exception as e:
            failed_count += 1
            print(f"  Failed: {e}")

    print("\n" + "="*60)
    print("SYNC COMPLETE")
    print("="*60)
    print(f"\nSuccessfully uploaded: {uploaded_count} files")
    print(f"Failed: {failed_count} files")

    if download_dir.exists() and not list(download_dir.iterdir()):
        download_dir.rmdir()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nSync cancelled by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
