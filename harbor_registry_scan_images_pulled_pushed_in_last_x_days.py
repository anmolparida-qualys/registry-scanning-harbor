"""
#Objective
This script will parse through all Public and Private Projects and fetch artifacts that were pulled or pushed in the last X days.

#Prerequisites
- Ensure the user has admin permissions; otherwise, private registries will not be listed or accessible.
- Dependencies must be installed as required.

#Steps
1. Install dependencies if required — refer to the import section.
2. Update the configuration as needed. Both Harbor and Qualys <<MANDATORY>> Set Environment Variables

"""
import os
import sys
import requests
from requests.auth import HTTPBasicAuth
from datetime import datetime, timedelta, UTC

# === Set environment variable ===

""" Harbor Config """
harbor_url = os.environ.get("HARBOR_URL")
harbor_username = os.environ.get("HARBOR_USERNAME")
harbor_password = os.environ.get("HARBOR_PASSWORD")
days = int(os.environ.get("DAYS", 7))  # Default to 7 if not set

""" Qualys Config """
# Existing registry on Qualys Portal - Open the registry copy UUID from URL
qualys_registry_uuid = os.environ.get("QUALYS_REGISTRY_UUID")

# update as per your pod, example "https://gateway.qg2.apps.qualys.com")
qualys_api_gateway_url = os.environ.get("QUALYS_API_GATEWAY_URL")

# Container Security > Configuration > Access Token (Make sure to copy the token part only)
qualys_access_token = os.environ.get("QUALYS_ACCESS_TOKEN")

""" Harbor Registry Projects/Repository/Artifactory """


def get_paginated_results(url, page=1, page_size=100, query_params=None):
    results = []
    if query_params is None:
        query_params = {}

    while True:
        params = {"page": page, "page_size": page_size, **query_params}
        response = requests.get(url, params=params, auth=HTTPBasicAuth(harbor_username, harbor_password), verify=True)
        data = response.json()
        if response.status_code == 401:
            sys.exit(f"[ERROR] Unable to Login to Registry [401], please update config.json")
        if not response.ok:
            break
        if not data:
            break
        results.extend(data)
        page += 1
    return results


def get_harbor_artifacts(days):
    cutoff = datetime.now(UTC) - timedelta(days=days)

    pushed_images_payload = []
    pulled_images_payload = []

    projects = get_paginated_results(f"{harbor_url}/api/v2.0/projects")

    project_list = []
    for project in projects:
        project_list.append(project["name"])

    for project in project_list:
        url_get_repositories = f"{harbor_url}/api/v2.0/projects/{project}/repositories"
        repos = get_paginated_results(url_get_repositories)

        for repo in repos:
            repository = repo["name"].split(f"{project}/")[1]
            repo = repo["name"]  # repository also has the project name for scanning project/repo

            url_get_artifacts = f"{harbor_url}/api/v2.0/projects/{project}/repositories/{repository}/artifacts"
            artifacts = get_paginated_results(url_get_artifacts)

            for artifact in artifacts:
                if artifact['tags'] is not None:
                    tag = artifact['tags'][0]['name']
                    repo_tag = {"repo": repo, "tag": tag}

                    # check push time
                    push_time = artifact.get("push_time")
                    if push_time:
                        push_dt = datetime.fromisoformat(push_time.replace("Z", "+00:00"))
                        if push_dt >= cutoff:
                            pushed_images_payload.append(repo_tag)

                    # check pull time
                    pull_time = artifact.get("pull_time")
                    if pull_time:
                        pull_dt = datetime.fromisoformat(pull_time.replace("Z", "+00:00"))
                        if pull_dt >= cutoff:
                            pulled_images_payload.append(repo_tag)

    print(f"\n=== Images PUSHED in last {days} days ===")
    print(pushed_images_payload)

    print(f"\n=== Images PULLED in last {days} days ===")
    print(pulled_images_payload)

    return pushed_images_payload, pulled_images_payload


""" Qualys Registry Sensor On Demand Scan Job"""


def schedule_on_demand_scan_job(registry_uuid: str, repo_tag_list: list):
    url = f"{qualys_api_gateway_url}/csapi/v1.3/registry/{registry_uuid}/schedule"
    headers_auth = {'Authorization': f'Bearer {qualys_access_token}'}
    json_payload = {
        "filters": [
            {
                "days": None,
                "repoTags": repo_tag_list
            }
        ],
        "name": "OnDemand Scan Schedule",
        "onDemand": True,
        "schedule": "00:00",
        "pushedDateFilter": None,
        "forceScan": False,
        "registryType": "Harbor",
        "additionalFilters": None
    }
    try:
        response = requests.post(url, headers=headers_auth, json=json_payload)
        print(f"Scan Job Created  - {response.json()}")
    except requests.exceptions.ProxyError:
        print(f"Please update the config.json. Proxy can not be null if proxy_needed is true, set accordingly")


if __name__ == "__main__":
    print(f"===== Start of Script =====\n")
    print(f"Getting all artifacts using Harbor Native Registry APIs, time varies depending on the number of artifacts")
    # get all artifacts to be scanned in the mentioned time period.
    pushed_images_payload, pulled_images_payload = get_harbor_artifacts(days)

    # On Demand scan job for pushed_images
    if pushed_images_payload:
        schedule_on_demand_scan_job(qualys_registry_uuid, repo_tag_list=pushed_images_payload)

    # On Demand scan job for scan job pulled_images
    if pulled_images_payload:
        schedule_on_demand_scan_job(qualys_registry_uuid, repo_tag_list=pulled_images_payload)

    print(f"\n===== End of Script =====")
