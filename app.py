#!/usr/bin/env python3

from aws_cdk import App, Environment, Stack

from cdk_stacks.fastapi.fastapi_stack import fastapi_stack


app = App()

# Get Deployment Parameters from cdk.json
project_name        = app.node.try_get_context("project_name")


#Get runtime parameters from context option passed with cdk deploy
stage = app.node.try_get_context("stage")

if stage == "dev":
    allowed_origins = "'*'"
elif stage == "stg":
    allowed_origins = "'https://stg.kitsa.site'"
elif stage == "prd":
    allowed_origins = "'https://kitsa.com'"


if stage in ['dev', 'stg', 'prd']:

    environment = Environment(account=app.node.try_get_context("account_id_" + stage)
                             ,region=app.node.try_get_context("default_region_" + stage)
                             )



    fastapi_stack = fastapi_stack(app,
                    project_name + "-agentic-fastapi-stack-" + stage,
                    env             = environment,
                    project_name    = project_name,
                    stage           = stage,
                    )

app.synth()
