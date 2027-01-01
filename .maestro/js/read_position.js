// "01:05" or "01:02:03", as copied from the player, in seconds.
output.position = maestro.copiedText.trim().split(':').reduce((total, part) => total * 60 + Number(part), 0)
