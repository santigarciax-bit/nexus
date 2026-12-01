# Signing the Windows downloads with SignPath (free for open source)

A signed NexAi.exe and NexAi-Setup.exe stop Windows SmartScreen warnings and are what
Smart App Control needs. The build already contains the signing steps; they switch on
when the secret below exists.

## 1. Apply (you do this once)
1. Go to https://signpath.org/ -> **Apply for free open source code signing** (SignPath Foundation).
2. Give the public repo `https://github.com/santigarciax-bit/nexus`, a short description,
   and the licence (the repo needs an OSI open-source licence file; add one if asked, e.g. MIT).
3. Wait for approval. They create an organization for you on https://app.signpath.io/.

## 2. Set up the project in SignPath
1. Create a project with slug **nexai**.
2. Trusted build system: add **GitHub.com** and link the repo.
3. Artifact configurations (two), slugs **exe** and **setup**:

   exe:
   ```xml
   <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
     <zip-file>
       <pe-file path="NexAi.exe"><authenticode-sign/></pe-file>
     </zip-file>
   </artifact-configuration>
   ```
   setup:
   ```xml
   <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
     <zip-file>
       <pe-file path="NexAi-Setup.exe"><authenticode-sign/></pe-file>
     </zip-file>
   </artifact-configuration>
   ```
4. Signing policy slug **release-signing** (or set the repo variable `SIGNPATH_POLICY`).
5. Create an API token (CI user) with permission to submit to that policy.

## 3. Give GitHub the keys
Repo -> Settings -> Secrets and variables -> Actions:
- Secret `SIGNPATH_API_TOKEN` = the API token
- Variable `SIGNPATH_ORG_ID` = your SignPath organization ID

Then publish a release. The Windows job signs NexAi.exe, builds the installer around it,
signs the installer, and fails if either signature is not valid.
