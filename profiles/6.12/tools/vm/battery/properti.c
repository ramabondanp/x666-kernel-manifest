// SPDX-License-Identifier: GPL-2.0-only
/* Pengganti layanan properti Android, yang tidak ada di VM. */
int property_get(const char *key, char *value, const char *fallback)
{
	const char *from = fallback ? fallback : "";
	int i;

	/* nvram_daemon menandai partisinya siap dengan nilai ini. */
	for (i = 0; key[i]; i++)
		if (key[i] == '_' && key[i + 1] == 'i' && key[i + 2] == 'n' && key[i + 3] == 'i')
			from = "Ready";
	for (i = 0; from[i] && i < 91; i++)
		value[i] = from[i];
	value[i] = 0;
	return i;
}
