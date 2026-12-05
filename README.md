# Setup

## NiFi
Navigate to nifi directory and create credentials to log in to the NiFi service.

```bash
cd nifi
touch .env
```

Paste the following to the .env file and replace [USERNAME] and [PASSWORD] with your own. Make sure password is at least 12 characters long. Otherwise NiFi will generate random credentials.

```bash
SINGLE_USER_CREDENTIALS_USERNAME=[USERNAME]
SINGLE_USER_CREDENTIALS_PASSWORD=[PASSWORD]
```

Go back to the root directory.
```bash
cd ..
```

## Secrets

Create a secrets directory in the project's root. 
```bash
mkdir secrets
cd secrets
```

### OpenAQ
1. Create an account at [OpenAQ](https://openaq.org/) and copy your API key from account settings.
2. Create the secret file in the `secrets/` directory:

```bash
touch secrets/openaq_api_key.txt
```

3. Paste your API key into `secrets/openaq_api_key.txt` (no spaces or extra lines).


### OpenSky secrets
Create an account at [OpenSky](https://opensky-network.org/) and request credentials for API client. You will be given a JSON file with your ID and a secret.

```bash
touch opensky_client_id.txt opensky_client_secret.txt
```

Add the following files to the secrets directory. Paste your ID and secret into those files respectively.

Navigate back to the root directory.
```bash
cd ..
```
