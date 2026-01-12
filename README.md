# OneDrive to Google Drive Sync Tool

This script compares files between OneDrive and Google Drive, identifies missing files in each location, and uploads missing files from OneDrive to Google Drive.

## Features

- Lists all files in both OneDrive and Google Drive
- Compares files by path and identifies differences
- Shows files missing in each location
- Uploads missing files from OneDrive to Google Drive
- Preserves folder structure during upload
- Runtime authentication for both services
- Token caching for faster subsequent runs

## Prerequisites

### 1. OneDrive Setup (Azure App Registration)

1. Go to [Azure Portal](https://portal.azure.com/)
2. Navigate to **App registrations** → **New registration**
3. Configure:
   - **Name**: OneDrive Sync Tool (or any name)
   - **Supported account types**: Personal Microsoft accounts only
   - **Redirect URI**: Leave blank for now
4. Click **Register**
5. After creation, note down the **Application (client) ID**
6. Go to **Authentication** tab:
   - Click **Add a platform** → **Mobile and desktop applications**
   - Check the checkbox for `https://login.microsoftonline.com/common/oauth2/nativeclient`
   - Click **Configure**
7. Go to **API permissions** tab:
   - Click **Add a permission** → **Microsoft Graph** → **Delegated permissions**
   - Add: `Files.Read`, `Files.Read.All`
   - Click **Add permissions**
   - (Optional) Click **Grant admin consent** if you're an admin

### 2. Google Drive Setup (OAuth2 Credentials)

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the **Google Drive API**:
   - Go to **APIs & Services** → **Library**
   - Search for "Google Drive API"
   - Click **Enable**
4. Create OAuth2 credentials:
   - Go to **APIs & Services** → **Credentials**
   - Click **Create Credentials** → **OAuth client ID**
   - If prompted, configure the OAuth consent screen:
     - User Type: External
     - Fill in app name, email
     - Add scopes: `../auth/drive`
     - Add your email as a test user
   - Application type: **Desktop app**
   - Name: OneDrive Sync (or any name)
   - Click **Create**
5. Download the credentials:
   - Click the download icon next to your OAuth 2.0 Client ID
   - Save the JSON file as `google_credentials.json` in the `temp/` directory of this project

## Installation

1. Install the required dependencies:

```bash
pip install -r scripts/sync_requirements.txt
```

Or install individually:

```bash
pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client msal requests
```

2. Create the temp directory if it doesn't exist:

```bash
mkdir -p temp
```

3. Place your Google credentials file:

```bash
# Download from Google Cloud Console and save as:
# temp/google_credentials.json
```

## Usage

Run the script:

```bash
python scripts/sync_onedrive_to_gdrive.py
```

### Authentication Flow

1. **OneDrive Authentication**:
   - Enter your Azure App Client ID when prompted
   - You'll receive a device code and URL
   - Open the URL in a browser
   - Enter the device code
   - Sign in with your Microsoft account
   - Approve the permissions

2. **Google Drive Authentication**:
   - A browser window will automatically open
   - Sign in with your Google account
   - Approve the permissions
   - The browser will close automatically

### What Happens Next

1. The script lists all files in OneDrive
2. The script lists all files in Google Drive
3. Compares the two lists and shows:
   - Files in OneDrive but NOT in Google Drive
   - Files in Google Drive but NOT in OneDrive
4. Asks for confirmation before uploading
5. Downloads each missing file from OneDrive
6. Uploads to Google Drive with the same folder structure
7. Shows progress and final summary

## File Structure

```
temp/
├── google_credentials.json       # Your Google OAuth2 credentials (manual)
├── google_drive_token.pickle     # Auto-generated Google token cache
├── onedrive_token_cache.bin      # Auto-generated OneDrive token cache
└── onedrive_downloads/           # Temporary download directory (auto-cleaned)
```

## Token Caching

- Both OneDrive and Google Drive tokens are cached
- Subsequent runs won't require re-authentication
- Tokens are stored in the `temp/` directory
- Delete token files to force re-authentication

## Examples

### First Run

```
$ python scripts/sync_onedrive_to_gdrive.py

OneDrive to Google Drive Sync Tool
============================================================

Enter your OneDrive App Client ID:
(Get it from https://portal.azure.com/ -> App registrations)
Client ID: 12345678-1234-1234-1234-123456789abc

============================================================
ONEDRIVE AUTHENTICATION
============================================================

To sign in, use a web browser to open the page https://microsoft.com/devicelogin
and enter the code ABC123DEF to authenticate.

OneDrive authentication successful

============================================================
GOOGLE DRIVE AUTHENTICATION
============================================================

A browser window will open for authentication...

Google Drive authentication successful

============================================================
Step 3: Listing files in OneDrive
============================================================
Found 125 files in OneDrive

============================================================
Step 4: Listing files in Google Drive
============================================================
Found 98 files in Google Drive

============================================================
Step 5: Comparing files
============================================================

Files in OneDrive but NOT in Google Drive: 27
  - /Documents/report.pdf
  - /Photos/vacation.jpg
  ... and 25 more

Files in Google Drive but NOT in OneDrive: 0

============================================================
Step 6: Upload missing files to Google Drive
============================================================

Upload 27 files to Google Drive? (yes/no): yes

Processing: /Documents/report.pdf
  Downloading from OneDrive...
  Creating/finding folder structure...
  Uploading to Google Drive...
  Success (1/27)

...

============================================================
SYNC COMPLETE
============================================================

Successfully uploaded: 27 files
Failed: 0 files
```

## Troubleshooting

### Error: "Client ID is required"
- Make sure you entered your Azure App Client ID correctly

### Error: "Google credentials file not found"
- Download OAuth2 credentials from Google Cloud Console
- Save as `temp/google_credentials.json`

### Error: "Failed to create device flow"
- Check your Azure app permissions
- Make sure you added the redirect URI in Azure portal
- Verify the app has `Files.Read` and `Files.Read.All` permissions

### Error: "insufficient authentication scopes"
- Delete the token cache files in `temp/`
- Run the script again to re-authenticate with proper scopes

### OneDrive authentication hangs
- Make sure you're entering the device code correctly
- Try clearing browser cookies/cache
- Use an incognito/private browsing window

## Security Notes

- Never commit `temp/` directory to version control (already in .gitignore)
- Keep your OAuth credentials secure
- Token files contain sensitive access tokens
- The script only requests read permissions for OneDrive
- The script requests full Google Drive access for uploading

## Limitations

- Large files may take time to upload
- No progress bar for individual file uploads
- Does not sync file modifications (only new files)
- Does not delete files from Google Drive
- Compares by file path only, not content hash

## Future Enhancements

- Bidirectional sync
- Content-based comparison using hashes
- Incremental sync with modification dates
- Progress bars for large uploads
- Parallel uploads for better performance
- Dry-run mode to preview changes
