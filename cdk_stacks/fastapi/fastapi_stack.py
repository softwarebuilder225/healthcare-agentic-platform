from constructs import Construct
import json
from aws_cdk import (
    Stack,
    aws_ec2 as _ec2,
    aws_ecs as _ecs,
    aws_iam as _iam,
    aws_ssm as _ssm,
    aws_logs as _logs,
    aws_servicediscovery as _servicediscovery,
    Duration,
    RemovalPolicy,
    aws_secretsmanager as _secretsmanager
)

class fastapi_stack(Stack):

    def __init__(self, 
                 scope: Construct, 
                 construct_id: str,
                 project_name: str,
                 stage: str,
                 **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        env_account = Stack.of(self).account
        env_region = Stack.of(self).region
        type = 'agent'
        db_type = 'portal'
        github_token_secret = _secretsmanager.Secret.from_secret_name_v2(self, f"{project_name}-github-access-token-{type}-{stage}", "GITHUB_ACCESS_TOKEN")

        # -------------------------------------------------------------
        # SSM Parameters
        # -------------------------------------------------------------

        kitsa_pre_cicd_infra_vpc = _ec2.Vpc.from_lookup(
            self,
            f"{project_name}-apb-fastapi-stack-vpc-{stage}",
            vpc_id = _ssm.StringParameter.value_from_lookup(self, f'/{project_name}/{stage}/cdk/kitsa_pre_cicd_infra/vpc_id'))

        # Create security group for FastAPI service
        nextjs_fargate_fastapi_fargate_security_group = _ec2.SecurityGroup.from_security_group_id(
            self,
            f"{project_name}-apb-nextjs-ssm-nextjs-fargate-fastapi-fargate-sg-id-{stage}",
            security_group_id=_ssm.StringParameter.value_for_string_parameter(
                self, 
                f"/{project_name}/{stage}/website/sg/fastapi/nextjs_fargate_fastapi_fargate/sg_id")
        )

        # -------------------------------------------------------------
        # Service Discovery Namespace
        # -------------------------------------------------------------
        
        # Create the Cloud Map private DNS namespace in this stack
        namespace = _servicediscovery.PrivateDnsNamespace(
            self,
            f"{project_name}-apb-service-discovery-namespace-{type}-{stage}",
            name = f"{project_name}-{type}-{stage}.local",
            vpc = kitsa_pre_cicd_infra_vpc,
            description = f"Private DNS namespace for {project_name} {stage} environment"
        )
        
        # Store the service discovery details in SSM for other stacks to use if needed
        _ssm.StringParameter(
            self,
            f'{project_name}-apb-service-discovery-namespace-id-{type}-{stage}',
            description = f'Service Discovery Namespace ID for Project: {project_name}, Type: {type}, Stage: {stage}',
            parameter_name = f'/{project_name}/{stage}/{type}/service_discovery/namespace_id',
            string_value = namespace.namespace_id,
            tier = _ssm.ParameterTier.STANDARD
        )
        
        _ssm.StringParameter(
            self,
            f'{project_name}-apb-service-discovery-namespace-name-{type}-{stage}',
            description = f'Service Discovery Namespace Name for Project: {project_name}, Type: {type}, Stage: {stage}',
            parameter_name = f'/{project_name}/{stage}/{type}/service_discovery/namespace_name',
            string_value = namespace.namespace_name,
            tier = _ssm.ParameterTier.STANDARD
        )

        # -------------------------------------------------------------
        # ECS Cluster, Task Definition, Container
        # -------------------------------------------------------------

        # Create new ECS cluster
        fastapi_ecs_cluster = _ecs.Cluster(
            self,
            f"{project_name}-apb-fastapi-ecs-cluster-{stage}",
            cluster_name = f"{project_name}-apb-fastapi-ecs-cluster-{stage}",
            vpc = kitsa_pre_cicd_infra_vpc
        )

        # Create new task definition
        fastapi_fargate_task = _ecs.FargateTaskDefinition(
            self,
            f"{project_name}-apb-fastapi-task-definition-{stage}",
            family = f"{project_name}-apb-fastapi-task-definition-{stage}",
            memory_limit_mib = 4096,  # 4GB - typically enough for FastAPI
            cpu = 1024,  # 1 vCPU - adjust based on your workload
            runtime_platform={
                "cpu_architecture": _ecs.CpuArchitecture.X86_64,
                "operating_system_family": _ecs.OperatingSystemFamily.LINUX
            }
        )
        
        # --------------------------------------------------------------
        # ADD IAM POLICIES
        # --------------------------------------------------------------

        # Define the IAM policy statement for ssm:GetParameter / ssm:GetParameters
        # (get_parameters() batches multiple params in one call — plural form required)
        policy_ssm_parameter_access = _iam.PolicyStatement(
            actions = ["ssm:GetParameter", "ssm:GetParameters"],
            effect = _iam.Effect.ALLOW,
            resources = ["arn:aws:ssm:"+env_region+":"+env_account+":parameter/*"]
        )

        # KMS permissions for JWT signing (RS256 via KMS)
        # IAM KMS policies must reference key ARNs, not alias ARNs — alias ARNs are
        # only valid for IAM actions that operate on the alias itself (kms:CreateAlias etc.).
        # For cryptographic operations (Sign/GetPublicKey/DescribeKey) we use resource="*"
        # and scope the grant with kms:ResourceAliases so only our JWT keys are covered.
        policy_kms_jwt_access = _iam.PolicyStatement(
            actions = [
                "kms:Sign",
                "kms:GetPublicKey",
                "kms:DescribeKey",
            ],
            effect = _iam.Effect.ALLOW,
            resources = ["*"],
            conditions = {
                "ForAnyValue:StringLike": {
                    "kms:ResourceAliases": [
                        f"alias/{project_name}-{stage}-jwt-current",
                        f"alias/{project_name}-{stage}-jwt-previous",
                    ]
                }
            }
        )

        policy_secret_access = _iam.PolicyStatement(
            actions = [
                "secretsmanager:DescribeSecret",
                "secretsmanager:GetSecretValue"
            ],
            effect = _iam.Effect.ALLOW,
            resources = ["arn:aws:secretsmanager:"+env_region+":"+env_account+":secret:*"]
        )


        policy_ses_email_access = _iam.PolicyStatement(
            actions = [
                "ses:SendEmail",
                "ses:SendRawEmail"
            ],
            effect = _iam.Effect.ALLOW,
            resources = ["*"]
        )

        policy_ecs_access = _iam.PolicyStatement(
            actions=[
                "ecs:RunTask",
                "ecs:DescribeTasks",
                "ecs:ListTasks",
                "ecs:DescribeTaskDefinition",
                "ecr:GetAuthorizationToken",
                "ecr:BatchGetImage",
                "ecr:GetRepositoryPolicy"
            ],
            effect=_iam.Effect.ALLOW,
            resources=[
                f'arn:aws:ecs:{env_region}:{env_account}:task-definition/*',  # ECS task definition
                f'arn:aws:ecr:{env_region}:{env_account}:repository/*'  # ECR repository
            ]
        )
        policy_iam_pass_role_access = _iam.PolicyStatement(
            actions=[
                "iam:PassRole"
            ],
            effect=_iam.Effect.ALLOW,
            resources=[
                f'arn:aws:iam::{env_account}:role/kitsa-*'
            ]
        )
        
        # S3 access policy for document upload operations
        policy_s3_access = _iam.PolicyStatement(
            actions=["s3:*"],
            effect=_iam.Effect.ALLOW,
            resources=[
                f"arn:aws:s3:::*",  # Access to all S3 buckets
                f"arn:aws:s3:::*/*"  # Access to all objects in all S3 buckets
            ]
        )

        # Bedrock access policy for AI model invocation
        policy_bedrock_access = _iam.PolicyStatement(
            actions=["bedrock:*"],
            effect=_iam.Effect.ALLOW,
            resources=["*"]
        )

        # Attach the IAM policy to the IAM role associated with the Fargate task
        fastapi_fargate_task.add_to_task_role_policy(policy_ssm_parameter_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_kms_jwt_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_secret_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_ses_email_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_ecs_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_iam_pass_role_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_s3_access)
        fastapi_fargate_task.add_to_task_role_policy(policy_bedrock_access)

        # Create a log group with removal policy to avoid issues on cleanup
        fastapi_fargate_log_group = _logs.LogGroup(
            self,
            f"{project_name}-apb-fastapi-log-group-{stage}",
            log_group_name = f"{project_name}-apb-fastapi-log-group-{stage}",
            retention = _logs.RetentionDays.ONE_WEEK,
            removal_policy = RemovalPolicy.DESTROY 
        )

        # Add container to the fargate task - FastAPI specific configuration
        container = fastapi_fargate_task.add_container(
            f"{project_name}-apb-fastapi-container-{stage}",
            container_name = f"{project_name}-apb-fastapi-container-{stage}",
            image = _ecs.ContainerImage.from_asset(
                directory = './',
                file = 'cdk_stacks/fastapi/Dockerfile.fastapi',
            ),
            environment = { 
                "ENV_REGION"    : env_region,
                "PROJECT_NAME"  : project_name,
                "STAGE"         : stage,
                "TYPE"          : db_type,
                "ENVIRONMENT"   : 'server',
                "PYTHONPATH"    : "/app",
                "RUN_LOCAL"     : "False",
            },
            secrets = {"GITHUB_ACCESS_TOKEN": _ecs.Secret.from_secrets_manager(github_token_secret, "GITHUB_ACCESS_TOKEN")},
            port_mappings = [
                _ecs.PortMapping(
                    container_port=8000,
                    host_port=8000,
                    protocol=_ecs.Protocol.TCP
                )
            ],                                
            logging = _ecs.LogDriver.aws_logs(
                stream_prefix = project_name + '-fastapi-ecs-logs-' + stage, 
                log_group = fastapi_fargate_log_group
            )
        )

        fastapi_service = _ecs.FargateService(
            self,
            f"{project_name}-fastapi-service-{type}-{stage}",
            cluster                 =   fastapi_ecs_cluster,
            task_definition         =   fastapi_fargate_task,
            security_groups         =   [nextjs_fargate_fastapi_fargate_security_group],
            desired_count           =   2,
            service_name            =   f"{project_name}-fastapi-{type}-{stage}",
            vpc_subnets             =   _ec2.SubnetSelection(subnet_type=_ec2.SubnetType.PRIVATE_ISOLATED),
            assign_public_ip        =   False,
            deployment_controller   =   _ecs.DeploymentController(
                type                =   _ecs.DeploymentControllerType.ECS
            ),
            min_healthy_percent     =   100,
            max_healthy_percent     =   200,
            cloud_map_options       =   _ecs.CloudMapOptions(
                cloud_map_namespace =   namespace,
                name                =   f"{project_name}-fastapi-{type}-{stage}",
                dns_record_type     =   _servicediscovery.DnsRecordType.A,
                container_port      =   8000,
                dns_ttl             =   Duration.seconds(10)
            )
        )


        # Register the service in SSM for reference by other stacks if needed
        _ssm.StringParameter(
            self,
            f'{project_name}-fastapi-service-id-{type}-{stage}',
            description = f'FastAPI Service ID for Project: {project_name}, Type: {type}, Stage: {stage}',
            parameter_name = f'/{project_name}/{stage}/{type}/service_discovery/fastapi_service_id',
            string_value = fastapi_service.cloud_map_service.service_id,
            tier = _ssm.ParameterTier.STANDARD
        )
        
        _ssm.StringParameter(
            self,
            f'{project_name}-fastapi-service-arn-{type}-{stage}',
            description = f'FastAPI Service ARN for Project: {project_name}, Type: {type}, Stage: {stage}',
            parameter_name = f'/{project_name}/{stage}/{type}/service_discovery/fastapi_service_arn',
            string_value = fastapi_service.cloud_map_service.service_arn,
            tier = _ssm.ParameterTier.STANDARD
        )
        
        # Auto-scaling for FastAPI service
        scaling = fastapi_service.auto_scale_task_count(
            max_capacity    =   10,
            min_capacity    =   2
        )
        
        scaling.scale_on_cpu_utilization(
            f"{project_name}-{type}-apb-fastapi-cpu-scaling-{stage}",
            target_utilization_percent=70,
            scale_in_cooldown=Duration.seconds(300),
            scale_out_cooldown=Duration.seconds(60)
        )