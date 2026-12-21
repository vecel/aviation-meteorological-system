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
touch openaq_api_key.txt
```

3. Paste your API key into `secrets/openaq_api_key.txt` (no spaces or extra lines).


### OpenSky secrets
1. Create an account at [OpenSky](https://opensky-network.org/) and request credentials for API client. You will be given a JSON file with your ID and a secret.
2. Add the following files to the secrets directory. Paste your ID and secret into those files respectively.

```bash
touch opensky_client_id.txt opensky_client_secret.txt
```
3. Paste your client ID and secret into these files respectively.

Navigate back to the root directory.
```bash
cd ..
```

## Startup
Start environment from the project's root.
```bash
docker compose up -d
```

You should see service containers, their volumes, and network created. Verify all containers are UP.
```bash
docker ps -a
```

In the STATUS column you should see UP entries only. If any container exited, investigate its logs for troubleshooting.
```bash
docker logs [NAME]
```

## Isolated test environments

Use `compose.test.yaml` to start only the required stack. Each test run must use a unique `TEST_RUN_ID`; it becomes the Compose project name, which isolates its containers, network, and named volumes from other runs. Services are selected with profiles: `hadoop`, `kafka`, `spark`, `nifi`, `openaq`, or `openaq-ingestion`. The `openaq` profile also starts Kafka for the uploader.

```bash
export TEST_RUN_ID="test-$(date +%s)-$$"
docker compose -f compose.test.yaml --profile kafka up -d
# Run the test, then remove its containers and data:
docker compose -f compose.test.yaml down -v
```

For example, use `--profile hadoop` instead of `--profile kafka`, or pass multiple `--profile` options when a test needs multiple stacks. The `openaq-ingestion` profile requires `OPENAQ_TEST_API_KEY` in the environment. NiFi uses test-only login credentials in this Compose file. Do not reuse a run ID while its environment or volumes still exist.

### NiFi
NiFi flows are not created automatically and must be imported after first startup.

1. Navigate to `https://localhost:8443/nifi` in your web browser. You should see NiFi's login screen.
2. Log in with credentials created in [NiFi setup](#nifi).
3. Create a Process Group for each flow definition from `nifi/flows/` directory.

#### OpenSky REST API process group
1. Go to Controller Settings -> Parameter Providers and fetch parameters for OpenSky Secrets Provider. Create new Parameter Context with name OpenSky Secrets. Set `client_secret` as sensitive property and `client_id` as non-sensitive.
2. Navigate to Parameter Contexts -> OpenSky REST API Parameters -> Inheritance and drag newly created OpenSky Secrets context to the Selected Parameter Contexts.
3. Enable all services in the process group.
4. Start processors in every group.

> #### Troubleshooting
> In case of troubles with OpenSky Secrets Provider go to its configuration and set:
> 
> 1. Parameter Group Directories: /run/secrets/opensky
> 2. Parameter Value Encoding: Plain text

<!-- I did not verify it, but maybe you will have to configure ParameterProviders (enable and fetch) and then inherit secret ParameterContexts in contexts imported with flow definition. -->
