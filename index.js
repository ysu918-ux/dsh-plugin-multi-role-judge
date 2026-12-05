// DSH plugin entry. The actual capability is a skill directory mounted by
// cordis.patch.yml (customSkillDirs). This entry exists so the bundle satisfies
// the "exports apply(ctx)" convention used by DSH plugin catalogs.
export function apply(ctx) {
  ctx.logger.info('multi-role-judge skill bundle loaded')
}
