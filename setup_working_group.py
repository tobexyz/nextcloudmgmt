import requests
import caldav
import os
import sys
import time
import json
import getpass
from requests.auth import HTTPBasicAuth
from webdav3.client import Client



NEXTCLOUD_URL = os.getenv("NC_URL")
ANCHOR_USER = os.getenv("NC_ANCHOR_USER")
ANCHOR_APP_PW = os.getenv("NC_ANCHOR_APP_PW")
ALL_MEMBERS_GROUP = os.getenv("NC_ALL_MEMBERS_GROUP")
ADMIN_GROUP= os.getenv("NC_ADMIN_GROUP")
ANCHOR_GROUP = os.getenv("NC_ANCHOR_GROUP", "Anchor_Group")
QUOTA_GB_STR =  os.getenv("NC_QUOTA_GB")
QUOTA_GB = int(QUOTA_GB_STR)
PUBLIC_SUBFOLDER = os.getenv("NC_PUBLIC_SUBFOLDER")
RAW_SUBFOLDERS = os.getenv("NC_SUBFOLDERS")
SUBFOLDERS = [s.strip() for s in RAW_SUBFOLDERS.split(',')]
PUB_FOLDER_PREFIX = os.getenv("NC_PUB_FOLDER_PREFIX")
PRIV_FOLDER_PREFIX = os.getenv("NC_PRIV_FOLDER_PREFIX")

SLEEP_TIME = 0.1
# ---------------------


# Using the Anchor User for all API calls
auth = HTTPBasicAuth(ANCHOR_USER, ANCHOR_APP_PW)
ocs_headers = {"OCS-APIRequest": "true",               
               "Accept": "application/json"}

# Shared session: the password confirmation is stored server-side in the
# PHP session, so all calls must share the same cookie jar.
http = requests.Session()
http.auth = auth


def ocs_status(resp):
    """Return the OCS meta statuscode of a response, or None if there is none."""
    try:
        return resp.json().get("ocs", {}).get("meta", {}).get("statuscode")
    except (ValueError, AttributeError):
        return None


def ocs_ok(resp):
    """
    True if an OCS call succeeded.
    OCS v1 endpoints (ocs/v1.php and the /apps/groupfolders routes) answer
    HTTP 200 even on errors; the real result is in ocs.meta.statuscode
    (100 = ok for v1, 200 = ok for v2).
    """
    if resp.status_code != 200:
        return False
    code = ocs_status(resp)
    return code is None or code in (100, 200)


def ocs_error(resp):
    """Short error description of a failed OCS call."""
    try:
        meta = resp.json().get("ocs", {}).get("meta", {})
        if meta.get("statuscode") is not None:
            return f"HTTP {resp.status_code}, OCS {meta.get('statuscode')}: {meta.get('message', '')}"
    except (ValueError, AttributeError):
        pass
    return f"HTTP {resp.status_code}: {resp.text}"




def sleep():
    print(f"💤Sleeping a bit...")
    time.sleep(SLEEP_TIME)


def confirm_password():
    """
    Since the Nextcloud update, app passwords no longer bypass the password
    confirmation on sensitive endpoints (groups, groupfolders, ...).
    The real account password is asked interactively (never stored/logged)
    and confirmed once for this session (valid for ~30 minutes).
    The 2FA code is not needed for this step.
    """
    print(f"🔐 Password confirmation required for user '{ANCHOR_USER}'.")
    if os.getenv("NC_CONFIRM_PASSWORD_STDIN") == "1":
        # Used by the web page of nextcloud_tool.py: the password comes through a pipe,
        # never through an environment variable or the command line.
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password (not the app password): ")
    if not password:
        print("❌ No password entered.")
        return False
    try:
        resp = http.put(
            f"{NEXTCLOUD_URL}/ocs/v2.php/core/apppassword/confirm",
            headers=ocs_headers | {"Content-Type": "application/json"},
            data=json.dumps({"password": password}),
            timeout=10
        )
    finally:
        del password
    if resp.status_code == 200:
        print("✅ Password confirmed")
        return True
    print(f"❌ Password confirmation failed: {resp.status_code} {resp.text}")
    return False


def ensure_all_members_group():
    """Check if ALL_MEMBERS_GROUP exists, create if not."""
    if not ALL_MEMBERS_GROUP:
        print("⚠️  NC_ALL_MEMBERS_GROUP not set, skipping")
        return True
    
    print(f"Checking if group '{ALL_MEMBERS_GROUP}' exists...")
    resp = http.get(
        f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/groups",
        auth=auth, headers=ocs_headers
    )
    
    if not ocs_ok(resp):
        print(f"❌ Failed to list groups: {ocs_error(resp)}")
        return False
    
    groups = resp.json().get('ocs', {}).get('data', {}).get('groups', [])
    
    if ALL_MEMBERS_GROUP in groups:
        print(f"✅ Group '{ALL_MEMBERS_GROUP}' already exists")
        return True
    
    print(f"Group '{ALL_MEMBERS_GROUP}' not found, creating...")
    resp = http.post(
        f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/groups",
        auth=auth, headers=ocs_headers, data={"groupid": ALL_MEMBERS_GROUP}
    )
    
    if ocs_ok(resp):
        print(f"✅ Created group '{ALL_MEMBERS_GROUP}'")
        # Add anchor user to the group
        resp = http.post(
            f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/users/{ANCHOR_USER}/groups",
            auth=auth, headers=ocs_headers, data={"groupid": ALL_MEMBERS_GROUP}
        )
        if ocs_ok(resp):
            print(f"✅ Added anchor_user to '{ALL_MEMBERS_GROUP}'")
        else:
            print(f"⚠️  Could not add anchor_user to '{ALL_MEMBERS_GROUP}': {ocs_error(resp)}")
        return True
    else:
        print(f"❌ Failed to create group '{ALL_MEMBERS_GROUP}': {ocs_error(resp)}")
        return False


def grant_read_access(group_folder, subfolder):
    resp = http.post(f"{NEXTCLOUD_URL}/ocs/v2.php/apps/files_sharing/api/v1/shares",auth=auth, headers=ocs_headers, 
                     data={"path": f"{group_folder}/{subfolder}",
                         "shareType": 1,
                         "shareWith": f"{ALL_MEMBERS_GROUP}",
                         "permissions":17}) # 1 allow read + 16 allow share
    if resp.status_code != 200:
        print(f"❌ Failed to grant read access: {resp.text}")
        return False
    
    return True

def grant_write_access(group_name, group_folder, subfolder):   
    resp = http.post(f"{NEXTCLOUD_URL}/ocs/v2.php/apps/files_sharing/api/v1/shares",auth=auth, headers=ocs_headers, 
                     data={"path": f"{group_folder}/{subfolder}",
                        "shareType": 1,
                         "shareWith": f"{group_name}",
                         "permissions":31}) # 31 full access
    if resp.status_code != 200:
        print(f"❌ Failed to grant write access: {resp.text}")
        return False
    return True

def wait_for_mount(folder_name, timeout=30, interval=2):
    """Poll WebDAV until the new groupfolder is visible for the anchor user."""
    url = f"{NEXTCLOUD_URL}/remote.php/dav/files/{ANCHOR_USER}/{folder_name}"
    deadline = time.time() + timeout
    while True:
        resp = requests.request("PROPFIND", url, auth=auth, headers={"Depth": "0"})
        if resp.status_code in (200, 207):
            print(f"✅ Groupfolder '{folder_name}' is visible for {ANCHOR_USER}")
            return True
        print(f"   -> not visible yet (HTTP {resp.status_code})")
        if time.time() >= deadline:
            print(f"❌ Groupfolder '{folder_name}' never became visible for {ANCHOR_USER} "
                  f"(is {ANCHOR_USER} member of '{ADMIN_GROUP}'?)")
            return False
        time.sleep(interval)


def grant_acl_access(group_name, group_folder, subfolder, mask, permisisons):
    headers = {'Content-Type': 'application/xml'} | ocs_headers
    xml_body=f"""<?xml version="1.0"?>
        <d:propertyupdate  xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns" xmlns:nc="http://nextcloud.org/ns" xmlns:ocs="http://open-collaboration-services.org/ns">
          <d:set>
           <d:prop>
              <nc:acl-list> 
              <nc:acl>
              <nc:acl-mapping-type>group</nc:acl-mapping-type>
              <nc:acl-mapping-id>{group_name}</nc:acl-mapping-id>
              <nc:acl-mask>{mask}</nc:acl-mask>
              <nc:acl-permissions>{permisisons}</nc:acl-permissions></nc:acl></nc:acl-list>
              </d:prop>
          </d:set>
        </d:propertyupdate>"""
    response = requests.request(
        "PROPPATCH",
        f"{NEXTCLOUD_URL}/remote.php/dav/files/{ANCHOR_USER}/{group_folder}/{subfolder}",
        auth=auth,
        data=xml_body,
        headers=headers
    )
    
    if response.status_code in [200, 207]:
        print("✅ACL erfolgreich gesetzt!")
    else:
        print(f"❌ Fehler: {response.status_code} {response.text}")        
        return False
    return True

def create_group_folder(group_name):
    """
    Configures advanced permissions:
    - Main folder: Readable by everyone, writable by AK group.
    - Public subfolder: Inherits read access for everyone.
    - Internal subfolder: Hidden from everyone except the AK group.
    """
    print(f"Creating group folder...")
    folder_name = f"{group_name}"
    folder_req = http.post(
        f"{NEXTCLOUD_URL}/apps/groupfolders/folders",
        auth=auth, headers=ocs_headers, data={"mountpoint": folder_name}
    )

    if not ocs_ok(folder_req):
        print("❌ Error: Could not create group folder.")
        print(f"❌ API Error: {ocs_error(folder_req)}")
        return False
    print(f"   -> Folder req: {folder_req.json()}")
    folder_id = folder_req.json()['ocs']['data']['id']
    print(f"   -> Folder ID: {folder_id}")
    sleep()
    # Set Quota
    quota_bytes = QUOTA_GB * 1024 * 1024 * 1024
    print(f"   -> Setting quota to {QUOTA_GB} GB in bytes {quota_bytes}...")
    resp = http.post(
        f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/quota",
        auth=auth,
        headers=ocs_headers,
        data={"quota": quota_bytes},
        timeout=10
    )
    if not ocs_ok(resp):
        print(f"❌ Failed to create quota: {ocs_error(resp)}")
        return False
    sleep()
    # 1. Enable ACL support
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/acl",
              auth=auth, headers=ocs_headers, data={"acl": "1"})
    if not ocs_ok(resp):
        print(f"❌ Failed to enable acl: {ocs_error(resp)}")
        return False
    # Set Permissions (31 = All permissions, 1 = Read only)
    # give anchor_user permission to the groupfolder!!
    #   
    print("Add Admin group to groupfolder")   
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups",
                  auth=auth, headers=ocs_headers, data={"group": ADMIN_GROUP})
    if not ocs_ok(resp):
        print(f"❌ Failed to create premisson to group admin on groupfolder: {ocs_error(resp)}")
        return False
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups/{ADMIN_GROUP}",
                  auth=auth, headers=ocs_headers, data={"permissions": 31})
    if not ocs_ok(resp):
        print(f"❌ Failed to set premisson on groupfolder: {ocs_error(resp)}")
        return False
    print("✅ Successfully added Admin group to groupfolder")   
    # Set Permissions (31 = All permissions, 1 = Read only)
    # give group permission to the groupfolder!!
    #      
    print(f"Add group {group_name} to groupfolder")   
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups",
                  auth=auth, headers=ocs_headers, data={"group": group_name})
    if not ocs_ok(resp):
        print(f"❌ Failed to create premisson to group admin on groupfolder: {ocs_error(resp)}")
        return False
    
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups/{group_name}",
                  auth=auth, headers=ocs_headers, data={"permissions": 31}) 
    if not ocs_ok(resp):
        print(f"❌ Failed to set premisson on groupfolder: {ocs_error(resp)}")
        return False
    print(f"✅ Successfully added group {group_name} to groupfolder")   

    if not wait_for_mount(group_name):
        return False

    if not grant_acl_access(group_name, group_name, "", "30" ,"31"): #write on root for group       
        print(f"❌ Failed to grant write for group on root")
        return False
    else:
        print(f"✅ Grant write for group on root")    

    # Add Anchor_Group with full access for administration
    print(f"Add {ANCHOR_GROUP} to groupfolder")   
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups",
                  auth=auth, headers=ocs_headers, data={"group": ANCHOR_GROUP})
    if not ocs_ok(resp):
        print(f"❌ Failed to add {ANCHOR_GROUP} to groupfolder: {ocs_error(resp)}")
        return False
    
    resp = http.post(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups/{ANCHOR_GROUP}",
                  auth=auth, headers=ocs_headers, data={"permissions": 31}) 
    if not ocs_ok(resp):
        print(f"❌ Failed to set permissions on groupfolder for {ANCHOR_GROUP}: {ocs_error(resp)}")
        return False
    print(f"✅ Successfully added {ANCHOR_GROUP} to groupfolder")   

    # No ACL needed on root - group permissions on folder are sufficient

    
    # Create subfolder structure via WebDAV

    options = {
        'webdav_hostname': f"{NEXTCLOUD_URL}/remote.php/dav/groupfolders/{ANCHOR_USER}/{folder_name}",
        'webdav_login': ANCHOR_USER,
        'webdav_password': ANCHOR_APP_PW,
    }

    client = Client(options)
    for sub in SUBFOLDERS:
        if sub != PUBLIC_SUBFOLDER:            
            subfolder_name = f"{PRIV_FOLDER_PREFIX}_{group_name}_{sub}"
        else:
            subfolder_name = f"{PUB_FOLDER_PREFIX}_{group_name}_{sub}"
        print(f"   -> Creating subfolder: {subfolder_name}")
        if client.check(subfolder_name):
            print(f"Folder '{subfolder_name}' already exists.")
        else:
            client.mkdir(subfolder_name)
            print(f"Successfully created folder: '{subfolder_name}'")
        sleep()
        
        if not grant_acl_access(group_name, group_name, subfolder_name, "30", "31"): #write on folder for group
            print(f"❌ Failed to grant write for group to subfolder {subfolder_name}")
            return False
        else:
            print(f"✅ Grant write access for group to subfolder {subfolder_name}")
        
        if not grant_write_access(group_name, folder_name,subfolder_name):
            print(f"❌ Failed to grant write for group to subfolder {subfolder_name}")
            return False
        else:
            print(f"✅ Grant write access for group to subfolder {subfolder_name}")
        if sub == PUBLIC_SUBFOLDER:            
            if not grant_read_access(folder_name,subfolder_name):
                print(f"❌ Failed to grant read access all to sub_folder {subfolder_name}")
                return False
            else:
                print(f"✅ Grant read access for all to subfolder {subfolder_name}")
        sleep()
 
    if not grant_acl_access(group_name, group_name, "", "30" ,"0"): #deny on root for group       
        print(f"❌ Failed to grant read for group on root")
        return False
    else:
        print(f"✅ Grant read for group on root")
        
	
    print("Remove Admin group from groupfolder")   
    resp = http.delete(f"{NEXTCLOUD_URL}/apps/groupfolders/folders/{folder_id}/groups/{ADMIN_GROUP}",
                  auth=auth, headers=ocs_headers)
    if not ocs_ok(resp):
        print(f"❌ Failed to remove admin group from groupfolder: {ocs_error(resp)}")
        return False
    print(f"✅ Successfully removed admin group from groupfolder")   



    return True
        


def create_and_share_calendar(calendar_name, share_with_group):
    """
    Creates a new calendar via WebDAV and shares it with a group.
    """
    #Create Calendar via CalDAV
    print(f"Creating calendar in anchor account...")
    try:
        client = caldav.DAVClient(f"{NEXTCLOUD_URL}/remote.php/dav", username=ANCHOR_USER, password=ANCHOR_APP_PW)
        principal = client.principal()
        cal_id=f"cal_{calendar_name.lower()}"
        new_cal = principal.make_calendar(name=f"{calendar_name}", cal_id=cal_id)
        print(f"✅ Calendar created: {new_cal.url}")
    except Exception as e:
        print(f"⚠️ Calendar info: {e} (It might already exist)")
        return False
    
    if not share_calendar_with_group(cal_id, share_with_group, True):
        return False
    if not share_calendar_with_group(cal_id, ALL_MEMBERS_GROUP, False):
        return False
    return True


def share_calendar_with_group(calendar_id, group_name, write_access):
    cal_url = f"{NEXTCLOUD_URL}/remote.php/dav/calendars/{ANCHOR_USER}/{calendar_id}/"

    # 2. Share it using the DAV share XML (Standard Webdav XML format)
    # Share 1: Full Access for the Group
    share_xml = f"""<?xml version="1.0" encoding="utf-8" ?>
    <O:share xmlns:D="DAV:" xmlns:O="http://owncloud.org/ns">
      <O:set>
        <D:href>principal:principals/groups/{group_name}</D:href>
        <O:share-type>1</O:share-type>        
      </O:set>
    </O:share>"""
   
    resp = http.post(
        cal_url, auth=auth, data=share_xml,
        headers={'Content-Type': 'text/xml'}
    )

    if resp.status_code != 200:
        print(f"   ❌ Failed to share calendar with group: {resp.text}")
        return False
    else:
        print(f"✅ Successfully shared calendar with group {group_name}")

    if not write_access:
        return True
    
    #grant write 
    share_xml = f"""<?xml version="1.0" encoding="utf-8" ?>
    <x4:share xmlns:x4="http://owncloud.org/ns">
      <x4:set>
        <x0:href xmlns:x0="DAV:">principal:principals/groups/{group_name}</x0:href>
        <x4:read-write/>
      </x4:set>
    </x4:share>"""
   
    resp = http.post(
        cal_url, auth=auth, data=share_xml,
        headers={'Content-Type': 'text/xml'}
    )

    if resp.status_code != 200:
        print(f"   ❌ Failed to grant calendar write to group: {resp.text}")
        return False
    else:
        print(f"✅ Successfully  granted calendar write to group {group_name}")
    
    return True


def check_collectives_app():
    """Check if collectives app is enabled."""
    resp = http.get(
        f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/apps?filter=enabled",
        auth=auth, headers=ocs_headers
    )
    
    if not ocs_ok(resp):
        print(f"❌ Failed to list enabled apps: {ocs_error(resp)}")
        return False
    
    apps = resp.json().get('ocs', {}).get('data', {}).get('apps', [])
    
    if 'collectives' in apps:
        print("✅ Collectives app is enabled")
        return True
    else:
        print("⚠️  Collectives app is disabled, skipping collective setup")
        return False


def create_circle_and_collective(group_name):
    # Check if collectives app is enabled
    if not check_collectives_app():
        print("Skipping collective setup...")
        return True
    
    # Note: Circles are the permission layer for Collectives
    # circles are automatically created by collective 
    #print(f"Creating Circle for {group_name}...")
    #circle_name=f"Circle_{group_name}"
    #circle_resp = http.post(
    #    f"{NEXTCLOUD_URL}/ocs/v2.php/apps/circles/circles",
    #    auth=auth,
    #    headers=ocs_headers,
    #    data={
    #        "name": circle_name,
    #        "config": 1,  # 1 = Secret (Mitglieder werden direkt eingebunden)
    #        "description": f"Circle for {group_name} Collective",
    #        "source": 1   # Signalisiert eine manuelle/App-Erstellung            
    #    }
    #)
    #
    #"personal": 0            

    #if circle_resp.status_code != 200 and circle_resp.status_code != 201:        
    #    print(f"❌ Failed to create Circle: {circle_resp.text}")
    #    return False
    #else:
    #    print(f"✅ Successfully created circle for group: {circle_name}")


    #circle_id = circle_resp.json()['ocs']['data']['id']
    #print(f"✅ Circle created: {circle_id}")

    #sleep()
    # Create the Collective
    print(f"Creating Collective '{group_name}'...")
    resp = http.post(
        f"{NEXTCLOUD_URL}/ocs/v2.php/apps/collectives/api/v1.0/collectives",
        auth=auth,
        headers=ocs_headers,
        data={
            "name": group_name,            
            "emoji":"👥"            
        }
    )

    if resp.status_code == 200:
        print(f"✅ Collective created successfully!")
    elif resp.status_code == 404:
        print(f"⚠️ Collective app not installed, skipping collective creation")
        return True
    else:
        print(f"❌ Failed to create Collective: {resp.text}")
        return False
    
    collective_id = resp.json()['ocs']['data']['collective']['id']
    circle_id = resp.json()['ocs']['data']['collective']['circleId']
    print(f"✅ Collective created: {collective_id}")
    print(f"✅ Circle created: {circle_id}")
    
    sleep()
    print(f"set collective to allow only moderators and administrators to edit")
    resp = http.put(
        f"{NEXTCLOUD_URL}/ocs/v2.php/apps/collectives/api/v1.0/collectives/{collective_id}/editLevel",
        auth=auth,
        headers=ocs_headers,
        data={"level": 4})
    

    if resp.status_code == 200:
        print(f"✅ Collective edit right to moderators and administrators successfully set!")
    else:
        print(f"❌ Failed set edit right to moderators and administrators on collective: {resp.text}")
        return False

    sleep()
    # contributor right to group
    if not add_group_to_circle(circle_id,group_name, 4):
        return False
    # Member right to all
    if not add_group_to_circle(circle_id,ALL_MEMBERS_GROUP, 1):
        return False


    return True


def add_group_to_circle(circle_id, group_name, level):
     # Add the Group to the Circle
    print(f"   -> Adding group '{group_name}' to Circle...")
    payload = json.dumps({"userId": group_name,"type":2})
    headers = ocs_headers | {"content-type":"application/json"}    
    resp = http.post(
        f"{NEXTCLOUD_URL}/ocs/v2.php/apps/circles/circles/{circle_id}/members",
        auth=auth,
        headers=headers,
        data=payload
    )
    if resp.status_code == 200:
        print(f"✅ Group added to Circle")
    else:
        print(f"❌ Failed to add group to Cricle: {resp.text}")
        return False
    sleep()
    member_id= resp.json()['ocs']['data']['id']
    print(f"member_id: {member_id}")
    
    
    
    if level == 1:
        print(f"✅ new groups already on level 1 no need to change the level for the group")
        return True
    set_grant_level_of_member(circle_id, member_id, level)
    
    return True

def set_grant_level_of_member(circle_id, member_id, level):
    # Grant level to member
    print(f"Granting level {level} to member {member_id} of circle {circle_id}")
    headers = ocs_headers | {"content-type":"application/json"} 
    resp = http.put(
        f"{NEXTCLOUD_URL}/ocs/v2.php/apps/circles/circles/{circle_id}/members/{member_id}/level",
        auth=auth,
        headers=headers,
        data=json.dumps({"level": level})
    )
    if resp.status_code == 200:
        print(f"✅ Member {member_id} granted as {level} to Circle")
    else:
        print(f"❌ Failed to grant {level} right to of member {member_id} to Cricle: {resp.text}")
        return False
    return True

def create_group(group_name):
    # 1. Create the User Group
    print(f"Creating group '{group_name}'...")
    response = http.post(
        f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/groups",
        auth=auth, headers=ocs_headers, data={"groupid": group_name}
    )

    if ocs_ok(response):
        print(f"✅ Group created: {group_name}")
    elif response.status_code == 200 and ocs_status(response) == 102:
        # OCS v1: 102 = group already exists
        print(f"ℹ️  Group '{group_name}' already exists")
    else:
        print("❌ Error: Could not create group.")
        print(f"❌ API Error: {ocs_error(response)}")
        return False
    sleep()
    # 2. Add Anchor User to the new group (Safety net)
    print(f"Adding anchor user to '{group_name}'...")
    response = http.post(
        f"{NEXTCLOUD_URL}/ocs/v1.php/cloud/users/{ANCHOR_USER}/groups",
        auth=auth, headers=ocs_headers, data={"groupid": group_name}
    )
    if ocs_ok(response):
        print(f"✅ Added anchor_user to the group")
    else:
        print("❌ Error: Could not add anchor user to the group.")
        print(f"❌ API Error: {ocs_error(response)}")
        return False
    return True


def create_talk_room(group_name):
    print(f"Creating Talk room for group '{group_name}'...")
    headers = ocs_headers | {"content-type":"application/json"}    
    resp = http.post(f"{NEXTCLOUD_URL}/ocs/v2.php/apps/spreed/api/v4/room",auth=auth, headers=headers, 
                     data=json.dumps({"roomType": 2, 
                                      "roomName": group_name,
                                      "listable":1,
                                      "participants":{"groups":[group_name]}}
                                      ))
    if resp.status_code == 200 or resp.status_code == 201:
        print(f"✅ Talk room for group {group_name} created.")
    else:
        print(f"❌ Failed to create Talk room for group: {resp.text}")
        return False
    return True    





def run_group_setup(group_name):
    """
    Automates the creation of a Nextcloud group, group folder with subfolders,
    and a shared calendar owned by the anchor user.
    """
    if len(group_name) < 3:
        print(f"\n💥 Group name too short.")
        return

    print(f"🚀 Starting automation for: {group_name}")

    if not confirm_password():
        print("❌ Stopping setup: password confirmation failed.")
        return False
    
    # Ensure ALL_MEMBERS_GROUP exists
    if not ensure_all_members_group():
        print("❌ Stopping setup due to group creation failure.")
        return False
    
    result = create_group(group_name)    
    
    if not result:
        print("❌ Stopping setup due to group creation failure.")
        return False

    result = create_group_folder(group_name)

    if not result:
        print("❌ Stopping setup due to folder creation failure.")
        return False

    result = create_circle_and_collective(group_name)

    if not result:
        print("❌ Stopping setup due to collective creation failure.")
        return False

    result = create_and_share_calendar(group_name,group_name)

    if not result:
        print("❌ Stopping setup due to calendar creation failure.")
        return False
    
    result = create_talk_room(group_name)
    if not result:
        print("❌ Stopping setup due to talk romm creation failure.")
        return False
    return True


if __name__ == "__main__":
    # The group name can be passed as argument (used by nextcloud_tool.py) or typed in.
    if len(sys.argv) > 1:
        group_name = sys.argv[1].strip()
    else:
        group_name = input("Enter name for new group (e.g., AK_Strategy): ").strip()
    if group_name:
        if run_group_setup(group_name):
            print(f"\n✨ Success! Group '{group_name}' is technically ready.")
        else:
            print(f"\n💥 Setup failed.")
            sys.exit(1)

    else:
        print("Abort: No group name provided.")
        sys.exit(1)
