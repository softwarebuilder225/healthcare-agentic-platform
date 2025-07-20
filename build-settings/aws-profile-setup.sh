#!/bin/bash

set -x

CROSS_ACCOUNT_ROLE_ARN="arn:aws:iam::${TARGET_ACCOUNT_ID}:role/${CROSS_ACCOUNT_ROLE}"


CREDS=$(aws sts assume-role \
--role-arn $CROSS_ACCOUNT_ROLE_ARN \
--role-session-name $(date '+%Y%m%d%H%M%S%3N') \
--duration-seconds 3600 \
--query '[Credentials.AccessKeyId,Credentials.SecretAccessKey,Credentials.SessionToken]' \
--output text)


export AWS_DEFAULT_REGION=$TARGET_REGION
export AWS_ACCESS_KEY_ID=$(echo $CREDS | cut -d' ' -f1)
export AWS_SECRET_ACCESS_KEY=$(echo $CREDS | cut -d' ' -f2)
export AWS_SESSION_TOKEN=$(echo $CREDS | cut -d' ' -f3)
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query 'Account' --output text)
