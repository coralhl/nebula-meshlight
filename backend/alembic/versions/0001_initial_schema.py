"""Initial Nebula Meshlight schema (frozen baseline snapshot)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30 00:00:00
"""
from alembic import op
import sqlalchemy as sa
revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None
BASELINE_TABLES = ['ca', 'system_settings', 'users', 'audit_events', 'networks', 'groups', 'nodes', 'resource_groups', 'dns_records', 'node_groups', 'resources', 'routes', 'setup_keys', 'policies', 'resource_group_members', 'route_groups']
BASELINE_DDL = [
    'CREATE TABLE ca (\n\tid SERIAL NOT NULL, \n\tname VARCHAR NOT NULL, \n\tcrt TEXT NOT NULL, \n\tkey TEXT NOT NULL, \n\tfingerprint VARCHAR, \n\tvalid_until TIMESTAMP WITHOUT TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (name)\n)',
    'CREATE TABLE system_settings (\n\tid SERIAL NOT NULL, \n\texternal_url VARCHAR(255), \n\tdefault_setup_key_ttl_hours INTEGER NOT NULL, \n\tagent_poll_interval_seconds INTEGER NOT NULL, \n\tpeer_cert_valid_days INTEGER NOT NULL, \n\tsecret_key_encrypted TEXT, \n\taccess_token_expire_minutes INTEGER, \n\tnebula_bin VARCHAR(255), \n\tnebula_cert_bin VARCHAR(255), \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)',
    'CREATE TABLE users (\n\tid SERIAL NOT NULL, \n\tusername VARCHAR NOT NULL, \n\tpassword_hash VARCHAR NOT NULL, \n\tis_admin BOOLEAN, \n\tPRIMARY KEY (id), \n\tUNIQUE (username)\n)',
    'CREATE TABLE audit_events (\n\tid SERIAL NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tuser_id INTEGER, \n\tusername VARCHAR(64), \n\taction VARCHAR(64) NOT NULL, \n\tobject_type VARCHAR(32) NOT NULL, \n\tobject_id INTEGER, \n\tnetwork_id INTEGER, \n\tdetails JSON, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(user_id) REFERENCES users (id)\n)',
    'CREATE INDEX ix_audit_events_action ON audit_events (action)',
    'CREATE INDEX ix_audit_events_created_at ON audit_events (created_at)',
    'CREATE INDEX ix_audit_events_network_id ON audit_events (network_id)',
    'CREATE TABLE networks (\n\tid SERIAL NOT NULL, \n\tname VARCHAR(64) NOT NULL, \n\tcidr VARCHAR(43) NOT NULL, \n\tca_id INTEGER NOT NULL, \n\tdns_domain VARCHAR(253), \n\tstate_version INTEGER NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_networks_name UNIQUE (name), \n\tFOREIGN KEY(ca_id) REFERENCES ca (id)\n)',
    'CREATE TABLE groups (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(63) NOT NULL, \n\tdescription VARCHAR(255), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id), \n\tCONSTRAINT uq_groups_network_name UNIQUE (network_id, name)\n)',
    'CREATE INDEX ix_groups_network_id ON groups (network_id)',
    'CREATE TABLE nodes (\n\tid SERIAL NOT NULL, \n\tname VARCHAR NOT NULL, \n\tip VARCHAR NOT NULL, \n\tcert TEXT, \n\tvalid_until TIMESTAMP WITHOUT TIME ZONE, \n\tca_id INTEGER, \n\tnetwork_id INTEGER, \n\tpublic_key TEXT, \n\tdns_name VARCHAR(63), \n\tis_lighthouse BOOLEAN NOT NULL, \n\tis_relay BOOLEAN NOT NULL, \n\tlighthouse_endpoint VARCHAR, \n\tcert_fingerprint VARCHAR, \n\tagent_token_hash VARCHAR, \n\tstatus VARCHAR NOT NULL, \n\tlast_seen TIMESTAMP WITH TIME ZONE, \n\tapplied_state_hash VARCHAR, \n\tapplied_state_version INTEGER, \n\tagent_version VARCHAR, \n\thostname VARCHAR, \n\tagent_status VARCHAR, \n\tlast_error TEXT, \n\tagent_logs JSON, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_nodes_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(ca_id) REFERENCES ca (id), \n\tCONSTRAINT uq_nodes_network_ip UNIQUE (network_id, ip), \n\tCONSTRAINT uq_nodes_agent_token_hash UNIQUE (agent_token_hash), \n\tFOREIGN KEY(network_id) REFERENCES networks (id), \n\tCONSTRAINT uq_nodes_network_dns_name UNIQUE (network_id, dns_name)\n)',
    'CREATE INDEX ix_nodes_network_id ON nodes (network_id)',
    'CREATE TABLE resource_groups (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(63) NOT NULL, \n\tdescription VARCHAR(255), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id), \n\tCONSTRAINT uq_resource_groups_network_name UNIQUE (network_id, name)\n)',
    'CREATE INDEX ix_resource_groups_network_id ON resource_groups (network_id)',
    'CREATE TABLE dns_records (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(63) NOT NULL, \n\tpeer_id INTEGER, \n\tvalue VARCHAR(45), \n\tdescription VARCHAR(255), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_dns_records_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(peer_id) REFERENCES nodes (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id)\n)',
    'CREATE INDEX ix_dns_records_network_id ON dns_records (network_id)',
    'CREATE TABLE node_groups (\n\tnode_id INTEGER NOT NULL, \n\tgroup_id INTEGER NOT NULL, \n\tPRIMARY KEY (node_id, group_id), \n\tFOREIGN KEY(group_id) REFERENCES groups (id) ON DELETE CASCADE, \n\tFOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE\n)',
    'CREATE TABLE resources (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(128) NOT NULL, \n\tdescription VARCHAR(255), \n\tkind VARCHAR(16) NOT NULL, \n\tvalue VARCHAR(43) NOT NULL, \n\tvia_peer_id INTEGER NOT NULL, \n\tenabled BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_resources_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(via_peer_id) REFERENCES nodes (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id)\n)',
    'CREATE INDEX ix_resources_network_id ON resources (network_id)',
    'CREATE TABLE routes (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(128) NOT NULL, \n\tdescription VARCHAR(255), \n\tkind VARCHAR(16) NOT NULL, \n\tcidr VARCHAR(43), \n\tvia_peer_id INTEGER NOT NULL, \n\tenabled BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_routes_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(via_peer_id) REFERENCES nodes (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id)\n)',
    'CREATE INDEX ix_routes_network_id ON routes (network_id)',
    'CREATE TABLE setup_keys (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(128) NOT NULL, \n\tkey_hash VARCHAR NOT NULL, \n\tdefault_group_id INTEGER, \n\treusable BOOLEAN NOT NULL, \n\tmax_uses INTEGER, \n\tuses INTEGER NOT NULL, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\trevoked_at TIMESTAMP WITH TIME ZONE, \n\tcreated_by_id INTEGER, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (key_hash), \n\tFOREIGN KEY(default_group_id) REFERENCES groups (id), \n\tFOREIGN KEY(created_by_id) REFERENCES users (id), \n\tCONSTRAINT uq_setup_keys_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(network_id) REFERENCES networks (id)\n)',
    'CREATE INDEX ix_setup_keys_network_id ON setup_keys (network_id)',
    'CREATE TABLE policies (\n\tid SERIAL NOT NULL, \n\tnetwork_id INTEGER NOT NULL, \n\tname VARCHAR(128) NOT NULL, \n\tdescription VARCHAR(255), \n\tenabled BOOLEAN NOT NULL, \n\tsource_group_id INTEGER, \n\tdest_group_id INTEGER, \n\tdestination_type VARCHAR(16) NOT NULL, \n\tresource_id INTEGER, \n\tresource_group_id INTEGER, \n\tproto VARCHAR(16) NOT NULL, \n\tports JSON NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(network_id) REFERENCES networks (id), \n\tFOREIGN KEY(resource_id) REFERENCES resources (id), \n\tFOREIGN KEY(source_group_id) REFERENCES groups (id), \n\tCONSTRAINT uq_policies_network_name UNIQUE (network_id, name), \n\tFOREIGN KEY(resource_group_id) REFERENCES resource_groups (id), \n\tFOREIGN KEY(dest_group_id) REFERENCES groups (id)\n)',
    'CREATE INDEX ix_policies_network_id ON policies (network_id)',
    'CREATE TABLE resource_group_members (\n\tresource_id INTEGER NOT NULL, \n\tresource_group_id INTEGER NOT NULL, \n\tPRIMARY KEY (resource_id, resource_group_id), \n\tFOREIGN KEY(resource_id) REFERENCES resources (id) ON DELETE CASCADE, \n\tFOREIGN KEY(resource_group_id) REFERENCES resource_groups (id) ON DELETE CASCADE\n)',
    'CREATE TABLE route_groups (\n\troute_id INTEGER NOT NULL, \n\tgroup_id INTEGER NOT NULL, \n\tPRIMARY KEY (route_id, group_id), \n\tFOREIGN KEY(route_id) REFERENCES routes (id) ON DELETE CASCADE, \n\tFOREIGN KEY(group_id) REFERENCES groups (id) ON DELETE CASCADE\n)',
]

def upgrade():
    bind = op.get_bind()
    for statement in BASELINE_DDL:
        bind.execute(sa.text(statement))


def downgrade():
    for table in reversed(BASELINE_TABLES):
        op.execute(sa.text(f'DROP TABLE IF EXISTS "{table}" CASCADE'))
