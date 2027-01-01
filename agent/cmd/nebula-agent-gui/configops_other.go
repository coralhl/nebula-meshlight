//go:build !linux

package main

func applyConfigPatchWithPrivileges(patch agentConfigPatch) error {
	return applyAgentConfigPatch(patch)
}
