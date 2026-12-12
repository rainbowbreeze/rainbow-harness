#!/bin/bash

# Reapply all the standard configurations 

# Locally hosted SearXNG for browser search
python config_editor.py patch-env-searxng.txt ../hermes-edulogia/ -r
python config_editor.py patch-env-searxng.txt ../hermes-gasbuddy/ -r
python config_editor.py patch-env-searxng.txt ../hermes-newsreporter/ -r 
python config_editor.py patch-env-searxng.txt ../hermes-samantha/ -r
python config_editor.py patch-env-searxng.txt ../hermes-school/ -r
python config_editor.py patch-env-searxng.txt ../hermes-yellowfamily/ -r

# Locally hosted Firecrawl for web extract
python config_editor.py patch-env-firecrawl.txt ../hermes-edulogia/ -r
python config_editor.py patch-env-firecrawl.txt ../hermes-gasbuddy/ -r
python config_editor.py patch-env-firecrawl.txt ../hermes-newsreporter/ -r 
python config_editor.py patch-env-firecrawl.txt ../hermes-samantha/ -r
python config_editor.py patch-env-firecrawl.txt ../hermes-school/ -r
python config_editor.py patch-env-firecrawl.txt ../hermes-yellowfamily/ -r

# Locally hosted Camofox Browser for browser tools
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-edulogia/ -r
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-gasbuddy/ -r
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-newsreporter/ -r 
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-samantha/ -r
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-school/ -r
python config_editor.py patch-env-camofoxbrowser.txt ../hermes-yellowfamily/ -r

# Vertext model config
python config_editor.py patch-env-google_vertex_credentials-school.txt ../hermes-edulogia/ -r
python config_editor.py patch-env-google_vertex_credentials-gasbuddy.txt ../hermes-gasbuddy/ -r
python config_editor.py patch-env-google_vertex_credentials-newsreport.txt ../hermes-newsreporter/ -r 
python config_editor.py patch-env-google_vertex_credentials-samantha.txt ../hermes-samantha/ -r
python config_editor.py patch-env-google_vertex_credentials-school.txt ../hermes-school/ -r
python config_editor.py patch-env-google_vertex_credentials-yellowfamily.txt ../hermes-yellowfamily/ -r


# BRAIN folder usage
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-edulogia/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-edulogia/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-gasbuddy/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-gasbuddy/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-newsreporter/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-newsreporter/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-samantha/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-samantha/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-samantha/profiles/chronicler/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-samantha/profiles/chronicler/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-samantha/profiles/librarian/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-samantha/profiles/librarian/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-school/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-school/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-school/profiles/prof-socrates/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-school/profiles/prof-socrates/
python config_editor.py patch-agents-brain_mainfolder.txt ../hermes-yellowfamily/
python config_editor.py patch-env-brain_mainfolder.txt ../hermes-yellowfamily/

# Specific BRAIN skills
python config_editor.py patch-env-brain_links.txt ../hermes-edulogia/
python config_editor.py patch-env-brain_projects.txt ../hermes-edulogia/
python config_editor.py patch-env-brain_eventsdb.txt ../hermes-newsreporter/
python config_editor.py patch-env-brain_personaldiary.txt ../hermes-samantha/profiles/chronicler/
python config_editor.py patch-env-brain_aphorisms.txt ../hermes-samantha/profiles/librarian/
python config_editor.py patch-env-brain_dailycogito.txt ../hermes-samantha/profiles/librarian/
python config_editor.py patch-env-brain_healthrecords.txt ../hermes-yellowfamily/
python config_editor.py patch-env-brain_todosdb.txt ../hermes-yellowfamily/

# Discord
python config_editor.py patch-env-discord.txt ../hermes-edulogia/
python config_editor.py patch-env-discord.txt ../hermes-gasbuddy/
python config_editor.py patch-env-discord.txt ../hermes-newsreport/
python config_editor.py patch-env-discord.txt ../hermes-samantha/ -r
python config_editor.py patch-env-discord.txt ../hermes-school/profiles/prof-socrates/
python config_editor.py patch-env-discord.txt ../hermes-yellowfamily/

# Teacher role
python config_editor.py patch-agents-professor.txt ../hermes-school/profiles/prof-socrates/

# Measure twice, cut once 
python config_editor.py patch-soul-measuretwice.txt ../hermes-edulogia/
python config_editor.py patch-soul-measuretwice.txt ../hermes-newsreporter/ -r 
python config_editor.py patch-soul-measuretwice.txt ../hermes-samantha/ -r
python config_editor.py patch-soul-measuretwice.txt ../hermes-school/ -r
python config_editor.py patch-soul-measuretwice.txt ../hermes-yellowfamily/ -r

# Reply in Italian
python config_editor.py patch-soul-replyinitalian.txt ../hermes-edulogia/profiles/librarian
python config_editor.py patch-soul-replyinitalian.txt ../hermes-gasbuddy/
python config_editor.py patch-soul-replyinitalian.txt ../hermes-school/profiles/prof-socrates/
python config_editor.py patch-soul-replyinitalian.txt ../hermes-yellowfamily/

# Force Instructions in English because data can arrive in Italian
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-edulogia/
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-gasbuddy/
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-samantha/
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-samantha/profiles/librarian
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-samantha/profiles/chronicler
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-school/profiles/prof-socrates/
python config_editor.py patch-agents-instructionsinenglish.txt ../hermes-yellowfamily/



: '
# Refresh all the skills
export DOCKER_COMMAND="docker exec --user 1000:1000"
echo "Updating Edulogia skills"
$DOCKER_COMMAND hermes-edulogia hermes skills update
${DOCKER_COMMAND} hermes-edulogia librarian skills update
echo "Updating GasBuddy skills"
${DOCKER_COMMAND} hermes-gasbuddy hermes skills update
echo "Updating Newsreporter skills"
${DOCKER_COMMAND} hermes-newsreporter hermes skills update
echo "Updating Samantha skills"
${DOCKER_COMMAND} hermes-samantha hermes skills update
${DOCKER_COMMAND} hermes-samantha chronicler skills update
${DOCKER_COMMAND} hermes-samantha librarian skills update
echo "Updating School skills"
${DOCKER_COMMAND} hermes-school hermes skills update
${DOCKER_COMMAND} hermes-school prof-socrates skills update
echo "Updating YellowFamily skills"
${DOCKER_COMMAND} hermes-yellowfamily hermes skills update
'

: '
# SearNXG and Firecrawl
${DOCKER_COMMAND} hermes-edulogia hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-edulogia hermes config set web.extract_backend firecrawl
${DOCKER_COMMAND} hermes-edulogia librarian config set web.search_backend searxng
${DOCKER_COMMAND} hermes-edulogia librarian config set web.extract_backend firecrawl

${DOCKER_COMMAND} hermes-gasbuddy hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-gasbuddy hermes config set web.extract_backend firecrawl

${DOCKER_COMMAND} hermes-newsreporter hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-newsreporter hermes config set web.extract_backend firecrawl

${DOCKER_COMMAND} hermes-samantha hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-samantha hermes config set web.extract_backend firecrawl
${DOCKER_COMMAND} hermes-samantha chronicler config set web.search_backend searxng
${DOCKER_COMMAND} hermes-samantha chronicler config set web.extract_backend firecrawl
${DOCKER_COMMAND} hermes-samantha librarian config set web.search_backend searxng
${DOCKER_COMMAND} hermes-samantha librarian config set web.extract_backend firecrawl

${DOCKER_COMMAND} hermes-school hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-school hermes config set web.extract_backend firecrawl
${DOCKER_COMMAND} hermes-school prof-socrates config set web.search_backend searxng
${DOCKER_COMMAND} hermes-school prof-socrates config set web.extract_backend firecrawl

${DOCKER_COMMAND} hermes-yellowfamily hermes config set web.search_backend searxng
${DOCKER_COMMAND} hermes-yellowfamily hermes config set web.extract_backend firecrawl
'
