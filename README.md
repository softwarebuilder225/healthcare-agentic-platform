## 1. Initialize Environment

To manually create a virtualenv on MacOS and Linux:

```
python3 -m venv .venv
```

After the init process completes and the virtualenv is created, you can use the following
step to activate your virtualenv.

```
source .venv/bin/activate
```

Once the virtualenv is activated, you can install the required dependencies.

```
pip install -r requirements.txt
pip install --upgrade -r requirements.txt
```


## 2. Add Common Repo Submodule

```
git submodule add https://github.com/kitsaai/kitsa-commmon-repo.git _common
```
```
git submodule init
```
```
git submodule update
```
```
mkdir -p .git/modules/_common/info
touch .git/modules/_common/info/sparse-checkout
echo "common/" >> .git/modules/_common/info/sparse-checkout
cd _common
git config core.sparseCheckout true
git read-tree -mu HEAD
```

- Commit the Staged Changes - .gitmodules & common


# Clone the main repository with submodules
git clone --recursive https://github.com/kitsaai/kitsa-main-site-backend.git

# Or if already cloned
git submodule init
git submodule update

mkdir -p .git/modules/_common/info
touch .git/modules/_common/info/sparse-checkout
echo "common/" >> .git/modules/_common/info/sparse-checkout
cd _common
git config core.sparseCheckout true
git read-tree -mu HEAD



## 3. DEPLOY STACKS

DEPLOY BACKEND STACK IN DEV OR PRD

```
cdk deploy -c stage=dev --all
```

##### ALEMBIC MIGRATIONS

1. Create Revision File using -

```
alembic -c alembic.ini revision -m "<<Message>>>"
```

909c7a3463d8 - Initial DB & Schema
92ade6a3a1aa - Enums
abbfeaadfb67 - My Trials
f2baacb99586 - My Trial Agents
ab500bdb2700 - My Trial Access
c804f644f5c5 - My Trial Indexes



2. This would create revision file in alembic/versions directory. If creating a table, then a manual update to revision file is needed. Please look at earlier revisions for examples.

3.

```
STAGE=dev alembic upgrade +1
STAGE=stg alembic upgrade +1
STAGE=prd alembic upgrade +1
```


```
STAGE=dev alembic downgrade -1
STAGE=stg alembic downgrade -1
STAGE=prd alembic downgrade -1
```

# Alembics

13616dc93e75 - Initial DB & Schema
92ade6a3a1aa - Enums
abbfeaadfb67 - My Trials
f2baacb99586 - My Trial Agents
ab500bdb2700 - My Trial Access
c804f644f5c5 - My Trial Indexes

4114d6a9efa5 - Site Selection Schema & Enums
9ba8d6816373 - Site Selection
3fff98a3d307 - Site Selection Indexes


## 4. Locally Test Python Code

RUN THIS TO ADD UTIL LAYER TO PYTHON PATH

```
source .venv/bin/activate
PYTHONPATH="../_common:_common:../src-backend-app:src-backend-app:$PYTHONPATH"
export PYTHONPATH

For Windows
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH="../_common;../src-backend-app;$env:PYTHONPATH"
```

# start Steamlit
cd src-backend-app
streamlit run streamlit/handler_protocol_chat_test.py

python src-backend-app/streamlit/generate_token.py

# Start Main App
cd src-backend-app
uvicorn main:app --host 0.0.0.0 --port 8001 --reload



# FOR A NEW ENVIRONMENT
1. Initialize Reference Modules         - python src-backend-app/_initialize/ref_modules/handler_initialize_ref_modules.py
2. Initialize Reference Deliverables    - python src-backend-app/_initialize/ref_deliverables/handler_initialize_ref_deliverables.py
3. Initialize Reference Sections        - python src-backend-app/_initialize/ref_sections/handler_initialize_ref_sections.py
4. Initialize Reference Stages          - python src-backend-app/_initialize/ref_stages/handler_initialize_ref_stages.py

5. Initialize Models                    - python src-backend-app/_initialize/agent_models/handler_initialize_agent_models.py
6. Initiliaze Agents                    - python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py
7. Update Existing Initialized Sections - python src-backend-app/_initialize/agent_master/handler_update_section_agent_prompts.py


# For Demo
1. Load demo chats - src-backend-app/_initialize/demo_conversation/handler_protocol_demo_conversation.py