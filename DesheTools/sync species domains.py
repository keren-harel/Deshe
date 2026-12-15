# -*- coding: utf-8 -*-
"""
Sync species domains from speciesHierarchy.json.

Adds every species code from configuration/speciesHierarchy.json that is
missing from the given coded-value domains, in place, in the given workspace.

- "Species" = a node of the hierarchy that sits inside a group (not top level)
  and has no children. Top-level entries (forest types such as 'חורש',
  'מעורב מחטני - חורש') and groups (such as 'אורנים') are not added.
- Only ADDS codes. Existing codes, their descriptions and any group codes
  already in the domain are left untouched.
- Never creates or copies a domain, so no duplicate domains (_1, _2) appear.
- Codes in the domain that are not in the JSON are only reported.

Script tool parameters:
    0 - Workspace (geodatabase)                 [Workspace, required]
    1 - Domain names                            [String, multivalue, optional,
                                                 default: cvd_DominTree]
    2 - Preview only (report, change nothing)   [Boolean, optional, default: False]

Command line:
    python "sync species domains.py" <gdb> [domain1;domain2] [preview]
"""
import os
import sys
import json
import arcpy

DEFAULT_DOMAINS = ['cvd_DominTree']
configurationFolder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'configuration')
speciesHierarchy_path = os.path.join(configurationFolder, 'speciesHierarchy.json')


def msg(txt):
    arcpy.AddMessage(txt)


def warn(txt):
    arcpy.AddWarning(txt)


def readParameters():
    # GetParameterAsText reads the tool parameters, or sys.argv on the command line.
    workspace = arcpy.GetParameterAsText(0)
    if not workspace:
        print(__doc__)
        sys.exit(1)
    domainsText = arcpy.GetParameterAsText(1)
    preview = arcpy.GetParameterAsText(2).strip().lower() in ('true', 'preview', '1')
    domainNames = [d.strip().strip("'\"") for d in domainsText.split(';') if d.strip()]
    return workspace, domainNames or DEFAULT_DOMAINS, preview


def loadSpecies(path):
    """Returns an ordered dict {code: name} of species (leaves under a group)."""
    with open(path, encoding='utf-8') as f:
        hierarchy = json.load(f)
    species = {}

    def walk(nodes, depth):
        for name, code, _parent, children in nodes:
            code = str(code).strip()
            if children:
                walk(children, depth + 1)
            elif depth > 0 and code:
                if code in species and species[code] != name:
                    warn('Code %s appears twice in the JSON ("%s", "%s"); using "%s".'
                         % (code, species[code], name, species[code]))
                    continue
                species[code] = name

    walk(hierarchy, 0)
    return species


def castCode(code, fieldType):
    if fieldType in ('Short', 'Long', 'SmallInteger', 'Integer', 'BigInteger'):
        return int(code)
    if fieldType in ('Float', 'Double', 'Single'):
        return float(code)
    return code


def syncDomain(workspace, domain, species, preview):
    existing = {str(c).strip() for c in domain.codedValues.keys()}
    toAdd = [(c, n) for c, n in species.items() if c not in existing]
    notInJson = sorted(existing - set(species))

    msg('')
    msg('Domain "%s" (%s): %d codes, %d species missing.'
        % (domain.name, domain.type, len(existing), len(toAdd)))

    added, failed = 0, 0
    for code, name in toAdd:
        try:
            value = castCode(code, domain.type)
        except ValueError:
            warn('  skipped %s "%s": not valid for a %s domain.' % (code, name, domain.type))
            failed += 1
            continue
        if preview:
            msg('  would add %s  %s' % (code, name))
            continue
        try:
            arcpy.management.AddCodedValueToDomain(workspace, domain.name, value, name)
            msg('  added %s  %s' % (code, name))
            added += 1
        except arcpy.ExecuteError:
            warn('  failed to add %s "%s": %s' % (code, name, arcpy.GetMessages(2)))
            failed += 1

    if notInJson:
        msg('  Codes in the domain that are not species in the JSON (kept as is): %s'
            % ', '.join(notInJson))
    if not preview:
        msg('  Summary: %d added, %d failed.' % (added, failed))
    return failed


if __name__ == '__main__':
    workspace, domainNames, preview = readParameters()
    if not arcpy.Exists(workspace):
        arcpy.AddError('Workspace not found: %s' % workspace)
        sys.exit(1)

    species = loadSpecies(speciesHierarchy_path)
    msg('Species in %s: %d' % (os.path.basename(speciesHierarchy_path), len(species)))
    msg('Workspace: %s' % workspace)
    if preview:
        msg('PREVIEW ONLY - nothing will be changed.')

    domainsByName = {d.name: d for d in arcpy.da.ListDomains(workspace)}
    totalFailed = 0
    for domainName in domainNames:
        domain = domainsByName.get(domainName)
        if domain is None:
            warn('Domain "%s" does not exist in the workspace; skipped (no domain is created).' % domainName)
            continue
        if domain.domainType != 'CodedValue':
            warn('Domain "%s" is not a coded-value domain; skipped.' % domainName)
            continue
        totalFailed += syncDomain(workspace, domain, species, preview)

    if totalFailed:
        warn('%d codes could not be added. If the data is open in ArcGIS Pro, '
             'close it (schema lock) and run again.' % totalFailed)
