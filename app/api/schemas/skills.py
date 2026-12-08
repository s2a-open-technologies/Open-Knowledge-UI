# Open Knowledge UI - A privacy-focused, self-hosted RAG system
# SPDX-FileCopyrightText: 2026 S2A Open Technologies gGmbH
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 S2A Open Technologies gGmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.


"""Schemas fuer Skills."""

from pydantic import BaseModel


class SkillIn(BaseModel):
    name: str = ""
    description: str = ""
    instructions: str = ""


class SkillFileIn(BaseModel):
    path: str = ""
    content: str = ""


class SkillFileInfo(BaseModel):
    path: str
    kind: str
    size: int


class SkillOut(BaseModel):
    id: int
    name: str
    description: str = ""
    is_public: bool = False
    owner_id: int
    owner: str | None = None
    mine: bool = False
    version: int = 1
    has_scripts: bool = False
    files: list[SkillFileInfo] = []
    instructions: str | None = None
    updated_at: str | None = None


class SkillList(BaseModel):
    enabled: bool = True
    can_create: bool = False
    can_share: bool = False
    can_scripts: bool = False
    scripts_enabled: bool = False
    skills: list[SkillOut] = []


class SkillFileContent(BaseModel):
    path: str
    content: str
