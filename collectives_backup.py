import os
import re
import requests
import shutil
import sys
from datetime import datetime
from urllib.parse import unquote

# --- CONFIGURATION ---
NEXTCLOUD_URL = os.getenv("NC_URL")
ANCHOR_USER = os.getenv("NC_ANCHOR_USER")
ANCHOR_APP_PW = os.getenv("NC_ANCHOR_APP_PW")
NC_COLLECTIVES_FOLDER = os.getenv("NC_COLLECTIVES_FOLDER")
NC_COLLECTIVES_BACKUP_FOLDER = os.getenv("NC_COLLECTIVES_BACKUP_FOLDER")
NC_COLLECTIVES_BACKUP_COUNT = os.getenv("NC_COLLECTIVES_BACKUP_COUNT")



if not all([NEXTCLOUD_URL, ANCHOR_USER, ANCHOR_APP_PW, NC_COLLECTIVES_FOLDER, NC_COLLECTIVES_BACKUP_FOLDER]):
    print("Error: Missing required environment variables (NC_URL, NC_ANCHOR_USER, NC_ANCHOR_APP_PW, NC_COLLECTIVES_FOLDER, NC_COLLECTIVES_BACKUP_FOLDER)")
    sys.exit(1)

# Source folder to download from

REMOTE_SOURCE_PATH = f"/remote.php/dav/files/{ANCHOR_USER}/{NC_COLLECTIVES_FOLDER}/"

# Destination folder on Nextcloud for the final ZIP

REMOTE_TARGET_FOLDER = f"/remote.php/dav/files/{ANCHOR_USER}/{NC_COLLECTIVES_BACKUP_FOLDER}/"

LOCAL_TEMP_DIR = "./temp_collectives"
TIMESTAMP = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
ZIP_FILENAME = f"collectives_backup_{TIMESTAMP}.zip"
# Backups are rotated by the timestamp in their file name, not by the
# WebDAV lastmodified value (an RFC 1123 string that does not sort by date).
BACKUP_NAME_RE = re.compile(r"collectives_backup_(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})\.zip$")


class BackupError(Exception):
    """Raised when the backup cannot be completed reliably."""

def download_recursive(remote_url, local_path):
    """
    Recursively downloads files and directories via WebDAV.
    Raises BackupError on any failed request, so an incomplete backup is
    never uploaded. Returns the number of downloaded files.
    """
    file_count = 0
    if not os.path.exists(local_path):
        os.makedirs(local_path)

    headers = {'Depth': '1'}
    response = requests.request('PROPFIND', remote_url, auth=(ANCHOR_USER, ANCHOR_APP_PW), headers=headers)

    #print(f"PROPFIND {remote_url} - Status: {response.status_code}")
    
    if response.status_code != 207:
        raise BackupError(f"PROPFIND {remote_url} failed: expected 207, got {response.status_code}")

    # Extract items from XML response
    items = response.text.split('<d:response')[1:]
    #print(f"Found {len(items)} items")
    
    for item in items:
        href = item.split('<d:href>')[1].split('</d:href>')[0]
        decoded_href = unquote(href)
        full_remote_item_url = f"{NEXTCLOUD_URL}{href}"
        
        # Skip the current directory itself by comparing paths
        remote_path = remote_url.replace(NEXTCLOUD_URL, '')
        if decoded_href.rstrip('/') == unquote(remote_path).rstrip('/'):
            continue
            
        item_name = decoded_href.rstrip('/').split('/')[-1]
        local_item_path = os.path.join(local_path, item_name)

        if href.endswith('/'):
            file_count += download_recursive(full_remote_item_url, local_item_path)
        else:
            #print(f"Downloading: {item_name}")
            file_resp = requests.get(full_remote_item_url, auth=(ANCHOR_USER, ANCHOR_APP_PW))
            if file_resp.status_code != 200:
                raise BackupError(f"Download of {decoded_href} failed with status {file_resp.status_code}")
            with open(local_item_path, 'wb') as f:
                f.write(file_resp.content)
            file_count += 1
    return file_count

def upload_zip(local_zip_path, remote_target_url):
    """
    Uploads the created ZIP file back to Nextcloud.
    """
    print(f"Uploading {local_zip_path} to {remote_target_url}...")
    with open(local_zip_path, 'rb') as f:
        response = requests.put(remote_target_url, data=f, auth=(ANCHOR_USER, ANCHOR_APP_PW))

    if response.status_code == 404:
        print(f"Error: Backup folder does not exist at {REMOTE_TARGET_FOLDER}")
        sys.exit(1)
    elif response.status_code in [201, 204]:
        print("Upload successful!")
    else:
        print(f"Upload failed with status: {response.status_code}")
        sys.exit(1)

def cleanup_old_backups():
    """
    Remove old backups if count exceeds NC_COLLECTIVES_BACKUP_COUNT.
    """
    if not NC_COLLECTIVES_BACKUP_COUNT:
        return
    
    max_backups = int(NC_COLLECTIVES_BACKUP_COUNT)
    backup_folder_url = f"{NEXTCLOUD_URL}{REMOTE_TARGET_FOLDER}"
    
    headers = {'Depth': '1'}
    response = requests.request('PROPFIND', backup_folder_url, auth=(ANCHOR_USER, ANCHOR_APP_PW), headers=headers)
    
    if response.status_code != 207:
        print(f"Warning: could not list backups (status {response.status_code}), skipping rotation")
        return

    items = response.text.split('<d:response')[1:]
    hrefs = [item.split('<d:href>')[1].split('</d:href>')[0] for item in items]

    for href in select_backups_to_delete(hrefs, max_backups):
        delete_url = f"{NEXTCLOUD_URL}{href}"
        print(f"Deleting old backup: {href}")
        resp = requests.delete(delete_url, auth=(ANCHOR_USER, ANCHOR_APP_PW))
        if resp.status_code not in (200, 204):
            print(f"Warning: could not delete {href} (status {resp.status_code})")


def select_backups_to_delete(hrefs, max_backups):
    """
    Return the hrefs of the oldest backups beyond max_backups.
    Age comes from the timestamp in the file name; other files are ignored.
    """
    backups = []
    for href in hrefs:
        match = BACKUP_NAME_RE.search(unquote(href).rstrip('/'))
        if match:
            backups.append((match.group(1), href))
    # The name timestamp format sorts chronologically as text (oldest first)
    backups.sort()
    if len(backups) <= max_backups:
        return []
    return [href for _, href in backups[:len(backups) - max_backups]]

def cleanup_local_files():
    if os.path.exists(LOCAL_TEMP_DIR):
        shutil.rmtree(LOCAL_TEMP_DIR)
    if os.path.exists(ZIP_FILENAME):
        os.remove(ZIP_FILENAME)


if __name__ == "__main__":
    # Start from an empty temp dir, so leftovers of an earlier (failed) run
    # never end up in this backup.
    cleanup_local_files()
    try:
        # 1. Download all files
        print("Starting download...")
        try:
            file_count = download_recursive(f"{NEXTCLOUD_URL}{REMOTE_SOURCE_PATH}", LOCAL_TEMP_DIR)
        except (BackupError, requests.RequestException) as e:
            print(f"Error: {e}")
            print("Backup aborted, no backup uploaded and no old backups deleted.")
            sys.exit(1)
        if file_count == 0:
            print("Error: no files found in the collectives folder.")
            print("Backup aborted, no backup uploaded and no old backups deleted.")
            sys.exit(1)
        print(f"Downloaded {file_count} files.")

        # 2. Create ZIP archive
        print("Creating ZIP archive...")
        shutil.make_archive(ZIP_FILENAME.replace('.zip', ''), 'zip', LOCAL_TEMP_DIR)

        # 3. Upload ZIP to Nextcloud (exits on failure, so rotation only
        #    runs after a successful upload)
        target_url = f"{NEXTCLOUD_URL}{REMOTE_TARGET_FOLDER}{ZIP_FILENAME}"
        upload_zip(ZIP_FILENAME, target_url)

        # 4. Cleanup old backups
        cleanup_old_backups()
    finally:
        # 5. Cleanup local files
        print("Cleaning up local temporary files...")
        cleanup_local_files()

    print("Backup process finished.")
